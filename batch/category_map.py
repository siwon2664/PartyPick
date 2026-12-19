"""매핑 표 `category_map`: 방송 카테고리 → 스팀 게임 (README 3.5 계약 ⑥).

    python -X utf8 -m batch.category_map             # 만들기 → PostgreSQL category_map, 파일, games.aliases, 확인 목록
    python -X utf8 -m batch.category_map --dry-run   # 만들어서 요약만 보여 준다

| 상태               | is_game | app_id |
| 스팀 게임          | true    | 있음   |
| 스팀에 없는 게임   | true    | null   |  (LoL, 발로란트)
| 게임이 아님        | false   | null   |  (Just Chatting)
| 확인 전            | null    | null   |

자동으로 잇는 법
- Twitch: 게임 ID → IGDB (twitch_top_games, IGDB external ids) → 스팀. 한 IGDB 게임에 스팀 게임이 여럿이면
  리뷰가 가장 많은 추천 후보. IGDB에 없으면 확인 전 (이름으로 이으면 Poker·Art 같은 방송이 같은 이름 게임에 붙는다)
- 치지직·SOOP: 공백과 기호를 뺀 이름 (치지직은 영어 ID `Lethal_Company`도). 이름이 같은 게임이 여럿이면 추천 후보 중
  리뷰가 가장 많은 것 (confidence를 낮춤)
- 게임인지: 치지직은 categoryType (GAME/ETC), SOOP는 카테고리 나무 ("게임", "모바일게임" 아래면 게임),
  Twitch는 IGDB에 있으면 게임
- 손으로 고친 값 `mapping/category_map_manual.csv`가 항상 먼저다

카테고리는 수집한 방송 (data/live)과 공유 데이터의 Twitch 인기 2,000개, SOOP 카테고리 전체에서 모은다.
"""

import argparse
import csv
import glob
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

from collectors.common import LIVE, ROOT, FetchError, iso_utc, load_env, request_json, safe_error

DATA = ROOT / "data"
MANUAL = ROOT / "mapping" / "category_map_manual.csv"
OUT = DATA / "clean" / "category_map" / "category_map.parquet"
REVIEW = DATA / "clean" / "category_map" / "review_top.csv"
SOOP_GAME_PARENTS = {"00040000", "00360000"}  # 게임, 모바일게임
COLUMNS = ["platform", "category_id", "category_name", "is_game", "app_id", "igdb_id", "method", "confidence",
           "updated_at"]


def norm(text):
    """'Lethal_Company', 'R.E.P.O.', '리썰 컴퍼니' → 'lethalcompany', 'repo', '리썰컴퍼니'."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text)).casefold()
    return re.sub(r"[^0-9a-z가-힣]", "", t)


# ---------- 재료 ----------

def load_games():
    """이름 → [(추천 후보?, 리뷰 수, app_id)].

    상점의 '게임'과 Kaggle에만 있는 게임을 쓴다. 로스트아크·메이플스토리·패스 오브 엑자일 2는 한국 상점에서 막혀
    Kaggle 정보만 있지만 스팀 app_id와 동접이 있다. 이름만 아는 앱 (DLC가 많음)은 이름으로 잇지 않는다.
    """
    g = pd.read_parquet(DATA / "01_games/games.parquet",
                        columns=["app_id", "name", "name_en", "type_name", "info_source", "is_candidate",
                                 "review_count", "igdb_id"])
    g = g[((g.type_name == "game") & (g.info_source == "steam_store")) | g.info_source.str.startswith("kaggle")]
    by_name = defaultdict(list)
    for r in g.itertuples():
        key = (bool(r.is_candidate), int(r.review_count) if pd.notna(r.review_count) else 0, int(r.app_id))
        for n in {norm(r.name), norm(r.name_en)} - {""}:
            by_name[n].append(key)
    igdb_of = {int(a): int(i) for a, i in zip(g.app_id, g.igdb_id) if pd.notna(i)}
    rank = {int(a): (bool(c), int(rc) if pd.notna(rc) else 0) for a, c, rc in zip(g.app_id, g.is_candidate, g.review_count)}
    return by_name, igdb_of, rank


def load_igdb_links(rank):
    """Twitch 게임 ID → igdb_id, igdb_id → 스팀 app_id (여럿이면 추천 후보 중 리뷰가 가장 많은 것)."""
    ext = pd.read_parquet(DATA / "07_mapping/igdb_external_ids.parquet")
    twitch = {str(e): int(i) for i, e in zip(ext[ext.platform == "twitch"].igdb_id, ext[ext.platform == "twitch"].external_id)}
    top = pd.read_parquet(DATA / "07_mapping/twitch_top_games.parquet")
    for t, i in zip(top.twitch_game_id, top.igdb_id):
        if pd.notna(i):
            twitch.setdefault(str(t), int(i))
    steam = defaultdict(list)
    for i, e in zip(ext[ext.platform == "steam"].igdb_id, ext[ext.platform == "steam"].external_id):
        try:
            a = int(e)
        except (TypeError, ValueError):
            continue
        if a in rank:
            steam[int(i)].append(a)
    best = {i: max(apps, key=lambda a: rank[a]) for i, apps in steam.items()}
    return twitch, best


def collected_categories(days=None):
    """수집한 방송에서 (platform, category_id) → 이름, 시청자 합 (최근 days일, None이면 전부)."""
    since = None if days is None else datetime.now(timezone.utc) - timedelta(days=days)
    names, viewers = {}, defaultdict(int)
    for f in glob.glob(str(LIVE / "stream_viewers" / "*" / "dt=*" / "hour=*.jsonl")):
        for line in open(f, encoding="utf-8"):
            m = json.loads(line)
            if m["category_id"] is None:
                continue
            if since and m["polled_at"] < iso_utc(since):
                continue
            k = (m["platform"], m["category_id"])
            if m["category_name"]:
                names[k] = m["category_name"]
            else:
                names.setdefault(k, None)
            viewers[k] += m["viewer_count"] or 0
    return names, viewers


def static_categories():
    """공유 데이터의 Twitch 인기 2,000개와 SOOP 카테고리. SOOP는 (이름, 부모)."""
    names, soop_parent = {}, {}
    top = pd.read_parquet(DATA / "07_mapping/twitch_top_games.parquet")
    for t, n in zip(top.twitch_game_id, top.name):
        names[("twitch", str(t))] = n
    soop = pd.read_parquet(DATA / "07_mapping/soop_categories.parquet")
    for c, n, p in zip(soop.cate_no, soop.cate_name, soop.parent_cate_no):
        names[("soop", str(c))] = n
        soop_parent[str(c)] = None if p is None or pd.isna(p) else str(p)
    return names, soop_parent


def live_soop_tree(env):
    """SOOP 카테고리 나무 (오늘 것). 실패하면 빈 값 (공유 데이터 것으로 한다)."""
    try:
        js = request_json(requests.Session(), "GET", "https://openapi.sooplive.com/broad/category/list",
                          params={"client_id": env["SOOP_CLIENT_ID"]})
    except FetchError as e:
        print("SOOP 카테고리 실패:", safe_error(e))
        return {}, {}
    names, parent = {}, {}
    for top in js.get("broad_category") or []:
        names[str(top["cate_no"])], parent[str(top["cate_no"])] = top.get("cate_name"), None
        for c in top.get("child") or []:
            names[str(c["cate_no"])], parent[str(c["cate_no"])] = c.get("cate_name"), str(top["cate_no"])
    return names, parent


def chzzk_types(env):
    """치지직 지금 방송을 한 번 훑어 카테고리마다 GAME/ETC를 모은다. 전에 모은 것과 합쳐 data/clean에 둔다."""
    path = DATA / "clean" / "category_map" / "chzzk_category_types.json"
    known = json.loads(path.read_text("utf-8")) if path.exists() else {}
    s, hdr = requests.Session(), {"Client-Id": env["CHZZK_CLIENT_ID"], "Client-Secret": env["CHZZK_CLIENT_SECRET"]}
    nxt, seen = None, set()
    try:
        while True:
            params = {"size": 20, **({"next": nxt} if nxt else {})}
            content = request_json(s, "GET", "https://openapi.chzzk.naver.com/open/v1/lives", headers=hdr,
                                   params=params).get("content") or {}
            for d in content.get("data") or []:
                if d.get("liveCategory") and d.get("categoryType"):
                    known[d["liveCategory"]] = d["categoryType"]
            nxt = (content.get("page") or {}).get("next")
            if not nxt or nxt in seen or not content.get("data"):
                break
            seen.add(nxt)
    except FetchError as e:
        print("치지직 카테고리 종류 일부 실패:", safe_error(e))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known, ensure_ascii=False, sort_keys=True), "utf-8")
    return known


def load_manual(path=MANUAL):
    """platform, category_id, category_name, is_game, app_id, note. 빈 칸은 null."""
    rows = {}
    if not path.exists():
        return rows
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if not r.get("platform") or not r.get("category_id"):
                continue
            is_game = {"true": True, "false": False}.get((r.get("is_game") or "").strip().lower())
            app = (r.get("app_id") or "").strip()
            rows[(r["platform"].strip(), r["category_id"].strip())] = {
                "category_name": (r.get("category_name") or "").strip() or None,
                "is_game": is_game, "app_id": int(app) if app else None}
    return rows


# ---------- 잇기 ----------

def pick_by_name(by_name, *texts):
    """이름으로 고른 (app_id, confidence). 하나면 0.8, 여럿이면 추천 후보 중 리뷰가 가장 많은 것 0.6."""
    for t in texts:
        hits = by_name.get(norm(t))
        if hits:
            best = max(hits)
            return best[2], (0.8 if len(hits) == 1 else 0.6)
    return None, None


def auto_row(platform, cid, name, ctx):
    """자동 결과 한 줄 (is_game, app_id, igdb_id, confidence)."""
    by_name, igdb_of, twitch_igdb, igdb_steam, soop_parent, chzzk_type = ctx
    if platform == "twitch":
        igdb = twitch_igdb.get(cid)
        if igdb is not None:
            app = igdb_steam.get(igdb)
            return True, app, igdb, 0.95
        # IGDB에 없는 Twitch 카테고리는 대부분 게임이 아니다 (Poker, Art, ASMR). 이름이 같은 스팀 게임이 있어도 잇지 않는다
        return None, None, None, None

    if platform == "chzzk":
        kind = chzzk_type.get(cid)
        if kind == "ETC":
            return False, None, None, 0.9
        app, conf = pick_by_name(by_name, name, cid.replace("_", " "))
        if app:
            return True, app, igdb_of.get(app), conf
        return (True, None, None, 0.7) if kind == "GAME" else (None, None, None, None)

    # soop
    parent = soop_parent.get(cid)
    is_game = None if cid not in soop_parent else (cid in SOOP_GAME_PARENTS or parent in SOOP_GAME_PARENTS)
    if cid in SOOP_GAME_PARENTS:  # "게임" 자체는 여러 게임 묶음
        return False, None, None, 0.9
    if is_game is False:
        return False, None, None, 0.9
    app, conf = pick_by_name(by_name, name)
    if app:
        return True, app, igdb_of.get(app), conf
    return (True, None, None, 0.7) if is_game else (None, None, None, None)


def build(names, ctx, manual, now):
    rows = []
    for (platform, cid), name in sorted(names.items()):
        man = manual.get((platform, cid))
        if man is not None:
            app = man["app_id"]
            rows.append({"platform": platform, "category_id": cid, "category_name": man["category_name"] or name,
                         "is_game": True if app else man["is_game"], "app_id": app,
                         "igdb_id": ctx[1].get(app) if app else None, "method": "manual", "confidence": 1.0,
                         "updated_at": now})
            continue
        is_game, app, igdb, conf = auto_row(platform, cid, name, ctx)
        rows.append({"platform": platform, "category_id": cid, "category_name": name, "is_game": is_game,
                     "app_id": app, "igdb_id": igdb, "method": "auto", "confidence": conf, "updated_at": now})
    # 손으로만 적은 카테고리 (아직 수집에 안 나온 것)
    have = {(r["platform"], r["category_id"]) for r in rows}
    for (platform, cid), man in manual.items():
        if (platform, cid) not in have:
            app = man["app_id"]
            rows.append({"platform": platform, "category_id": cid, "category_name": man["category_name"],
                         "is_game": True if app else man["is_game"], "app_id": app,
                         "igdb_id": ctx[1].get(app) if app else None, "method": "manual", "confidence": 1.0,
                         "updated_at": now})
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df.astype({"app_id": "Int64", "igdb_id": "Int64", "is_game": "boolean", "confidence": "Float64"})


# ---------- 내보내기 ----------

DDL = """
CREATE TABLE IF NOT EXISTS category_map (
    platform      varchar(10)  NOT NULL,
    category_id   varchar(100) NOT NULL,
    category_name text,
    is_game       boolean,
    app_id        integer,
    igdb_id       integer,
    method        varchar(10)  NOT NULL,
    confidence    numeric(3,2),
    updated_at    timestamptz  NOT NULL,
    PRIMARY KEY (platform, category_id)
);
COMMENT ON TABLE category_map IS '방송 카테고리 → 스팀 게임 (README 3.5 계약 ⑥). B가 만들고 A는 읽기만 한다';
"""


def pg_connect():
    import psycopg2
    env = load_env()
    return psycopg2.connect(host=env.get("POSTGRES_HOST", "127.0.0.1"), port=env.get("POSTGRES_PORT", "5432"),
                            dbname=env["POSTGRES_DB"], user=env["POSTGRES_USER"], password=env["POSTGRES_PASSWORD"])


def save_pg(df):
    """표 전체를 한 번에 바꾼다 (트랜잭션 안에서 지우고 다시 넣음)."""
    from psycopg2.extras import execute_values
    values = [tuple(None if pd.isna(v) else (v.item() if hasattr(v, "item") else v) for v in r)
              for r in df[COLUMNS].itertuples(index=False)]
    with pg_connect() as conn, conn.cursor() as cur:
        cur.execute(DDL)
        cur.execute("DELETE FROM category_map")
        execute_values(cur, f"INSERT INTO category_map ({', '.join(COLUMNS)}) VALUES %s", values)
    return len(values)


def category_aliases(df):
    """app_id → 그 게임에 이어진 방송 카테고리 이름들 (games.aliases에 더한다)."""
    out = defaultdict(set)
    for app, name in zip(df.app_id, df.category_name):
        if pd.notna(app) and name:
            out[int(app)].add(str(name))
    return out


def update_aliases(df):
    """games 색인의 aliases = 영어 이름 (다르면) + 방송 카테고리 이름. B 필드라 B가 고친다."""
    from elasticsearch import helpers
    from batch.es import connect
    es = connect()
    extra = category_aliases(df)
    docs = es.mget(index="games", ids=list(extra), source=["name", "name_en"])["docs"]
    actions = []
    for d in docs:
        if not d.get("found"):
            continue
        src = d["_source"]
        names = {src.get("name_en")} | extra[int(d["_id"])]
        aliases = sorted(n for n in names if n and norm(n) != norm(src.get("name")))
        actions.append({"_op_type": "update", "_index": "games", "_id": d["_id"], "doc": {"aliases": aliases}})
    ok, _ = helpers.bulk(es, actions, raise_on_error=False)
    return ok


def review_list(df, viewers, top=200):
    """시청자 많은 순으로, 사람이 볼 것: 확인 전, 스팀에 없다고 나온 게임, 이름으로 여럿 중 고른 것."""
    d = df.copy()
    d["viewers"] = [viewers.get((p, c), 0) for p, c in zip(d.platform, d.category_id)]
    need = d.is_game.isna() | (d.is_game.fillna(False) & d.app_id.isna()) | (d.confidence.fillna(1) < 0.7)
    d = d[need & (d.method == "auto")].sort_values("viewers", ascending=False).head(top)
    REVIEW.parent.mkdir(parents=True, exist_ok=True)
    d[["platform", "category_id", "category_name", "is_game", "app_id", "confidence", "viewers"]].to_csv(
        REVIEW, index=False, encoding="utf-8-sig")
    return d


def summary(df, viewers):
    d = df.copy()
    d["viewers"] = [viewers.get((p, c), 0) for p, c in zip(d.platform, d.category_id)]
    state = pd.Series("확인 전", index=d.index)
    state[d.is_game.fillna(False) & d.app_id.notna()] = "스팀 게임"
    state[d.is_game.fillna(False) & d.app_id.isna()] = "스팀에 없는 게임"
    state[d.is_game.eq(False).fillna(False)] = "게임 아님"
    d["state"] = state
    t = d.groupby(["platform", "state"]).agg(카테고리=("category_id", "size"), 시청자=("viewers", "sum"))
    t["시청자 비율"] = (t.시청자 / t.groupby(level=0).시청자.transform("sum")).round(3)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    env = load_env()
    now = iso_utc(datetime.now(timezone.utc))

    by_name, igdb_of, rank = load_games()
    twitch_igdb, igdb_steam = load_igdb_links(rank)
    names, soop_parent = static_categories()
    live_names, live_parent = live_soop_tree(env)
    names.update({("soop", c): n for c, n in live_names.items()})
    soop_parent.update(live_parent)
    seen, viewers = collected_categories()
    for k, n in seen.items():
        if n or k not in names:
            names[k] = n or names.get(k)
    ctx = (by_name, igdb_of, twitch_igdb, igdb_steam, soop_parent, chzzk_types(env))
    df = build(names, ctx, load_manual(), now)

    print(summary(df, viewers).to_string())
    review = review_list(df, viewers)
    print(f"\n확인 목록 {len(review)}개 → {REVIEW.relative_to(ROOT)}")
    if args.dry_run:
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT, index=False)
    print(f"PostgreSQL category_map {save_pg(df)}행, 파일 {OUT.relative_to(ROOT)}")
    print(f"games.aliases 고침 {update_aliases(df)}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
