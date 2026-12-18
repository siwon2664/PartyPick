"""스팀 상점 게임 정보 수집 (B 담당, RAG 게임 문서 재료).

IStoreBrowseService/GetItems로 태그·짧은 설명·출시일·멀티 형태·리뷰 요약·한국어 지원·가격을 받음.
키 없이 호출 가능, 한 번에 100개씩 (250개부터는 URL이 너무 길어 414).

순서: ① 정적 메타데이터(hubert)에 없는 앱 (신작) → ② 메타데이터의 2023년 이후 출시작 → ③ 나머지 (--all일 때만).
요청한 앱마다 한 줄씩 기록하므로 끊기면 같은 명령으로 다시 실행하면 이어서 받음.

  python collect/steam_store_items.py --smoke        # 5개만, 화면 출력
  python collect/steam_store_items.py                # ①+② (약 1,550회)
  python collect/steam_store_items.py --all          # ①+②+③
"""
import argparse, csv, json, os, sys, time, zipfile
from datetime import datetime, timezone

import pandas as pd
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "steam_store")
APPLIST = os.path.join(ROOT, "data", "raw", "static", "steam_applist_20261211.csv")
META_ZIP = os.path.join(ROOT, "data", "archive (3).zip")
ITEMS_URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
TAGS_URL = "https://api.steampowered.com/IStoreService/GetTagList/v1/"
BATCH = 100

# 스팀 카테고리 id (상점 필터 기준)
MULTI = {1, 9, 20, 24, 27, 36, 37, 38, 39, 47, 48, 49}   # 멀티, 협동, MMO, 화면분할, 크로스플랫폼, PvP, LAN
COOP = {9, 38, 39, 48}
PVP = {36, 37, 47, 49}
ONLINE_COOP, ONLINE_PVP = 38, 36
LOCAL = {24, 37, 39}
KOREAN = 4  # elanguage

COLS = ["app_id", "success", "type", "name", "is_free", "is_early_access", "coming_soon", "release_date",
        "short_description", "developers", "publishers",
        "tag_ids", "tags_ko", "tags_en", "player_category_ids", "feature_category_ids",
        "is_multi", "is_coop", "is_pvp", "online_coop", "online_pvp", "local_multi",
        "review_count", "percent_positive", "review_score", "review_count_ko",
        "korean", "korean_audio", "korean_subtitles", "n_languages",
        "price_krw", "original_price_krw", "discount_pct", "priority", "collected_at"]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def get(url, params, interval, state):
    """간격 유지, 429는 120·240·360·480·600초 물러섰다 재시도, 5회 실패 시 중단."""
    for attempt in range(5):
        wait = state["last"] + interval - time.time()
        if wait > 0:
            time.sleep(wait)
        state["last"] = time.time()
        try:
            r = requests.get(url, params=params, timeout=60)
        except requests.RequestException as e:
            log(f"  연결 오류 {type(e).__name__}, 30초 뒤 재시도")
            time.sleep(30)
            continue
        state["calls"] += 1
        if r.status_code == 429:
            log(f"  429, {120 * (attempt + 1)}초 대기")
            time.sleep(120 * (attempt + 1))
            continue
        if r.status_code != 200:
            log(f"  HTTP {r.status_code}")
            return None
        try:
            return r.json()
        except ValueError:
            return None
    log("  재시도 5회 실패, 중단 (같은 명령으로 다시 실행하면 이어서 받음)")
    sys.exit(3)


def tag_names(state):
    p = os.path.join(OUT, "steam_tags.csv")
    if os.path.exists(p):
        t = pd.read_csv(p)
    else:
        rows = {}
        for lang, col in (("koreana", "name_ko"), ("english", "name_en")):
            js = get(TAGS_URL, {"language": lang}, 1.0, state) or {}
            for x in js.get("response", {}).get("tags", []):
                rows.setdefault(x["tagid"], {"tagid": x["tagid"]})[col] = x["name"]
        t = pd.DataFrame(rows.values())
        t.to_csv(p, index=False, encoding="utf-8")
        log(f"태그 목록 {len(t)}개 저장")
    return dict(zip(t.tagid, t.name_ko)), dict(zip(t.tagid, t.name_en))


def targets(include_all):
    al = pd.read_csv(APPLIST, usecols=["app_id"])
    g = pd.read_csv(zipfile.ZipFile(META_ZIP).open("steam_games.csv"), usecols=["app_id", "release_date"])
    g["rd"] = pd.to_datetime(g.release_date, errors="coerce")
    meta = set(g.app_id)
    p1 = sorted(set(al.app_id) - meta, reverse=True)                  # 신작: 최근 id부터
    p2 = sorted(set(g.app_id[g.rd >= "2023-01-01"]), reverse=True)
    out = [(a, 1) for a in p1] + [(a, 2) for a in p2]
    if include_all:
        seen = set(p1) | set(p2)
        out += [(a, 3) for a in sorted((set(al.app_id) | meta) - seen, reverse=True)]
    return out


def parse(it, app_id, prio, ko, en, now):
    row = dict.fromkeys(COLS, "")
    row.update(app_id=app_id, success=it.get("success", ""), priority=prio, collected_at=now)
    if it.get("success") != 1:
        return row
    bi, rel, rv = it.get("basic_info", {}), it.get("release", {}), it.get("reviews", {})
    cats = it.get("categories", {})
    pc = set(cats.get("supported_player_categoryids", []))
    tags = [t["tagid"] for t in it.get("tags", [])]
    ts = rel.get("steam_release_date") or rel.get("original_release_date")
    sf, sk = rv.get("summary_filtered", {}), rv.get("summary_language_specific", {})
    kor = [l for l in it.get("supported_languages", []) if l.get("elanguage") == KOREAN and l.get("supported")]
    bp = it.get("best_purchase_option", {})
    cents = lambda k: int(bp[k]) // 100 if bp.get(k) else ""
    row.update(
        type=it.get("type", ""), name=it.get("name", ""), is_free=int(bool(it.get("is_free"))),
        is_early_access=int(bool(it.get("is_early_access"))), coming_soon=int(bool(rel.get("is_coming_soon"))),
        release_date=datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else "",
        short_description=" ".join(bi.get("short_description", "").split()),
        developers="|".join(d["name"] for d in bi.get("developers", [])),
        publishers="|".join(d["name"] for d in bi.get("publishers", [])),
        tag_ids="|".join(map(str, tags)),
        tags_ko="|".join(ko.get(t, str(t)) for t in tags), tags_en="|".join(en.get(t, str(t)) for t in tags),
        player_category_ids="|".join(map(str, sorted(pc))),
        feature_category_ids="|".join(map(str, sorted(cats.get("feature_categoryids", [])))),
        is_multi=int(bool(pc & MULTI)), is_coop=int(bool(pc & COOP)), is_pvp=int(bool(pc & PVP)),
        online_coop=int(ONLINE_COOP in pc), online_pvp=int(ONLINE_PVP in pc), local_multi=int(bool(pc & LOCAL)),
        review_count=sf.get("review_count", ""), percent_positive=sf.get("percent_positive", ""),
        review_score=sf.get("review_score_label", ""), review_count_ko=sk.get("review_count", ""),
        korean=int(bool(kor)), korean_audio=int(bool(kor and kor[0].get("full_audio"))),
        korean_subtitles=int(bool(kor and kor[0].get("subtitles"))),
        n_languages=sum(1 for l in it.get("supported_languages", []) if l.get("supported")),
        price_krw=cents("final_price_in_cents"), original_price_krw=cents("original_price_in_cents"),
        discount_pct=bp.get("discount_pct", ""),
    )
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="2023년 이전 메타데이터 게임까지")
    ap.add_argument("--interval", type=float, default=1.5)
    ap.add_argument("--max-calls", type=int, default=3000)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    state = {"last": 0.0, "calls": 0}
    ko, en = tag_names(state)
    path = os.path.join(OUT, "store_items.csv")
    done = set(pd.read_csv(path, usecols=["app_id"]).app_id) if os.path.exists(path) else set()
    todo = [(x, p) for x, p in targets(a.all) if x not in done]
    if a.smoke:
        todo = [(3527290, 0), (3241660, 0), (730, 0), (4000000, 0)] + todo[:1]
    log(f"이미 받은 앱 {len(done)}개, 남은 앱 {len(todo)}개 ({(len(todo) + BATCH - 1) // BATCH}회 예정)")

    f = None if a.smoke else open(path, "a", newline="", encoding="utf-8")
    w = csv.DictWriter(f or sys.stdout, fieldnames=COLS)
    if f and not done:
        w.writeheader()
    stat = {"game_ok": 0, "multi": 0, "fail": 0}
    for i in range(0, len(todo), BATCH):
        if state["calls"] >= a.max_calls:
            log(f"호출 {state['calls']}회로 상한 도달, 중단 (다시 실행하면 이어서 받음)")
            break
        chunk = todo[i:i + BATCH]
        inp = {"ids": [{"appid": int(x)} for x, _ in chunk],
               "context": {"language": "koreana", "country_code": "KR"},
               "data_request": {"include_basic_info": True, "include_tag_count": 20, "include_release": True,
                                "include_reviews": True, "include_supported_languages": True}}
        js = get(ITEMS_URL, {"input_json": json.dumps(inp)}, a.interval, state)
        items = (js or {}).get("response", {}).get("store_items", [])
        if len(items) != len(chunk):
            log(f"  응답 {len(items)}개 / 요청 {len(chunk)}개 불일치, 이 묶음은 다음 실행 때 다시 받음")
            continue
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for (app_id, prio), it in zip(chunk, items):     # 응답은 요청 순서와 같음, id = 요청한 id
            if it.get("success") == 1 and it.get("id") not in (None, 0, app_id):
                log(f"  순서 불일치 {app_id} != {it.get('id')}, 중단")
                sys.exit(4)
            if it.get("success") == 1 and it.get("appid") not in (None, app_id):   # 옛 id가 다른 앱으로 연결됨
                with open(os.path.join(OUT, "app_aliases.csv"), "a", encoding="utf-8") as af:
                    af.write(f"{app_id},{it.get('appid')}\n")
            row = parse(it, app_id, prio, ko, en, now)
            w.writerow(row)
            if row["success"] == 1 and row["type"] == 0:
                stat["game_ok"] += 1
                stat["multi"] += row["is_multi"]
            elif row["success"] != 1:
                stat["fail"] += 1
        if f:
            f.flush()
        n = i // BATCH + 1
        if n % 50 == 0:
            log(f"{n}회 / {min(i + BATCH, len(todo))}개, 게임 {stat['game_ok']} (멀티 {stat['multi']}), 실패 {stat['fail']}")
    if f:
        f.close()
    log(f"끝: 호출 {state['calls']}회, 게임 {stat['game_ok']} (멀티 {stat['multi']}), 실패 {stat['fail']}")


if __name__ == "__main__":
    main()
