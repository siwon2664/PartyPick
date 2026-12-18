"""팀 공유용 데이터 만들기 (B 담당, 1회성).

data/ 안의 원본을 읽어 data/share/partypick_data_YYYYMMDD/ 에 Parquet으로 정리함.
원본은 읽기만 하고 바꾸지 않음. 행을 거르지 않고, 거를 때 쓰는 값은 컬럼으로 남김.
공유하지 않는 것: .salt, steamid·프로필 주소(UCSD 원본), 리뷰 본문, 수집 로그.

pyarrow가 있는 파이썬으로 실행:
  python collect/build_share_data.py            # 전체
  python collect/build_share_data.py games      # 일부만: games users reviews kozyriev ucsd history mapping
"""
import ast, csv, glob, gzip, io, json, os, re, sys, time, zipfile

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pc
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data")
RAW = os.path.join(D, "raw")
VERSION = "20261216"
OUT = os.path.join(D, "share", f"partypick_data_{VERSION}")

Z_HUBERT = os.path.join(D, "archive (3).zip")
Z_FRONKON = os.path.join(D, "archive (2).zip")
Z_KOZ = os.path.join(D, "archive.zip")
Z_OCT = os.path.join(D, "data (1).zip")            # 10월 수집분
MEND = os.path.join(D, "123")

MULTI_WORDS = ("Multi-player", "Co-op", "MMO", "PvP", "Shared/Split Screen", "Cross-Platform Multiplayer")


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def zopen(z, name):
    return zipfile.ZipFile(z).open(name)


def save(df, rel, preview=True):
    """Parquet 저장 + 엑셀로 열어 볼 수 있는 앞 100행 CSV."""
    p = os.path.join(OUT, rel + ".parquet")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = df if isinstance(df, pa.Table) else pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(t, p, compression="zstd", compression_level=9)
    if preview:
        save_preview(t.slice(0, 100).to_pandas(), rel)
    log(f"{rel}.parquet  {t.num_rows:,}행 {t.num_columns}열 {os.path.getsize(p) / 1e6:.1f}MB")


def save_preview(df, rel):
    v = os.path.join(OUT, "preview", rel.replace("/", "__") + ".csv")
    os.makedirs(os.path.dirname(v), exist_ok=True)
    df = df.copy()
    for c in df.columns:
        if df[c].map(lambda x: hasattr(x, "tolist") and not isinstance(x, (str, float, int))).any():
            df[c] = df[c].map(lambda x: "|".join(map(str, x)) if hasattr(x, "__iter__") else x)
        if df[c].dtype == object:
            df[c] = df[c].map(lambda x: x[:200] if isinstance(x, str) else x)
    df.to_csv(v, index=False, encoding="utf-8-sig")


def parse_list(s):
    """hubert: '["a","b"]' 또는 '{"a": 12, "b": 3}' (투표 수 포함) -> (이름 목록, 투표 수 목록 또는 None)"""
    if not isinstance(s, str) or len(s) < 3:
        return [], None
    v = json.loads(s)
    if isinstance(v, dict):
        return list(v), [int(x) for x in v.values()]
    return [x["description"] if isinstance(x, dict) else x for x in v], None     # [{"id":1,"description":"Action"}] 형식도 있음


def parse_langs(s):
    """'["English"]' 또는 'English<strong>*</strong>, Korean<br>...' (별표 = 음성 지원) -> (언어, 음성 언어)"""
    if not isinstance(s, str):
        return [], []
    if s.startswith("["):
        return json.loads(s), []
    body = s.split("<br>")[0]
    items = [x.strip() for x in body.split(",") if x.strip()]
    clean = lambda x: re.sub(r"<[^>]+>|\*", "", x).strip()
    return [clean(x) for x in items], [clean(x) for x in items if "*" in x]


def split(s, sep):
    return [x for x in s.split(sep) if x] if isinstance(s, str) else []


# ---------------------------------------------------------------- 게임
def igdb_players():
    """Steam 앱별 최대 인원. PC 행을 먼저 쓰고, 없으면 플랫폼 미지정, 그다음 다른 플랫폼."""
    e = pd.read_csv(os.path.join(RAW, "static", "igdb_external_games_20261211.csv"), dtype={"uid": str})
    e = e[(e.source == 1) & e.uid.str.fullmatch(r"\d+")].assign(app_id=lambda x: x.uid.astype("int64"))
    e = e.sort_values("game").drop_duplicates("app_id")[["app_id", "game"]].rename(columns={"game": "igdb_id"})
    m = pd.read_csv(os.path.join(RAW, "static", "igdb_multiplayer_modes_20261211.csv"))
    cols = {"onlinemax": "max_online", "onlinecoopmax": "max_online_coop",
            "offlinemax": "max_offline", "offlinecoopmax": "max_offline_coop"}
    m = m.rename(columns={**cols, "game": "igdb_id"})
    for c in cols.values():
        m[c] = m[c].where((m[c] > 0) & (m[c] <= 10000))      # 0과 99999999 같은 채움 값은 빈칸으로
    m = m[m[list(cols.values())].notna().any(axis=1)].copy()
    m["pri"] = m.platform.map(lambda p: 0 if p == 6 else 1 if pd.isna(p) else 2)
    m = m[m.pri == m.groupby("igdb_id").pri.transform("min")]
    g = m.groupby("igdb_id").agg({**{c: "max" for c in cols.values()}, "pri": "first"}).reset_index()
    g["max_players"] = g[list(cols.values())].max(axis=1)
    g["max_players_platform"] = g.pri.map({0: "pc", 1: "unspecified", 2: "other"})
    out = e.merge(g.drop(columns="pri"), on="igdb_id", how="left")
    for c in list(cols.values()) + ["max_players", "igdb_id"]:
        out[c] = out[c].astype("Int64")
    return out


def extra_names():
    """상점·메타데이터에 없는 앱의 이름 (DLC, 내려간 게임 등). 행동 데이터의 app_id를 풀 때 씀."""
    n = {}
    k = pd.read_csv(zopen(Z_KOZ, "games.csv"), usecols=["app_id", "title"])
    n.update({a: (t, "kozyriev") for a, t in zip(k.app_id, k.title)})
    with gzip.open(os.path.join(D, "australian_users_items.json.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            for it in ast.literal_eval(line)["items"]:
                n.setdefault(int(it["item_id"]), (it["item_name"], "ucsd"))
    for r in mendeley_info():
        if r["name"]:
            n.setdefault(r["app_id"], (r["name"], "mendeley"))
    e = pd.read_csv(os.path.join(RAW, "static", "igdb_external_games_20261211.csv"), dtype={"uid": str})
    e = e[(e.source == 1) & e.uid.str.fullmatch(r"\d+")]
    ig = pd.read_csv(os.path.join(RAW, "static", "igdb_games_20261211.csv"), usecols=["id", "name"]).set_index("id").name
    for u, g in zip(e.uid, e.game):
        if isinstance(ig.get(g), str):
            n.setdefault(int(u), (ig[g], "igdb"))
    return pd.DataFrame([(a, t, s) for a, (t, s) in n.items()], columns=["app_id", "name_x", "src_x"])


def build_games():
    s = pd.read_csv(os.path.join(RAW, "steam_store", "store_items.csv"), low_memory=False)
    ok = s.success == 1
    s["in_store"] = ok
    s.loc[ok & (s.app_id >= 0), "name"] = s.loc[ok, "name"].astype("string").str.strip()

    hc = ["app_id", "name", "release_date", "price", "estimated_owners", "developers", "publishers", "genres",
          "categories", "tags", "positive", "negative", "recommendations", "peak_ccu", "metacritic_score",
          "average_playtime_forever", "median_playtime_forever", "average_playtime_2weeks", "median_playtime_2weeks",
          "achievements", "dlc_count", "supported_languages", "full_audio_languages", "windows", "mac", "linux",
          "header_image", "website", "notes"]
    h = pd.read_csv(zopen(Z_HUBERT, "steam_games.csv"), usecols=hc, low_memory=False)
    h["meta_source"] = "hubert"
    for c in ("developers", "publishers", "genres", "categories", "full_audio_languages"):
        h[c] = h[c].map(lambda x: parse_list(x)[0])
    lg = h.supported_languages.map(parse_langs)
    h["supported_languages"] = lg.map(lambda x: x[0])
    h["full_audio_languages"] = [a or l[1] for a, l in zip(h.full_audio_languages, lg)]
    tv = h.tags.map(parse_list)
    h["tags"], h["votes"] = tv.map(lambda x: x[0]), tv.map(lambda x: x[1])

    f = pd.read_csv(zopen(Z_FRONKON, "games.csv"), low_memory=False)
    age = f[["AppID", "Required age"]].rename(columns={"AppID": "app_id", "Required age": "required_age"})
    f = f[~f.AppID.isin(h.app_id)].rename(columns={
        "AppID": "app_id", "Name": "name", "Release date": "release_date", "Price": "price",
        "Estimated owners": "estimated_owners", "Positive": "positive", "Negative": "negative",
        "Recommendations": "recommendations", "Peak CCU": "peak_ccu", "Metacritic score": "metacritic_score",
        "Average playtime forever": "average_playtime_forever", "Median playtime forever": "median_playtime_forever",
        "Average playtime two weeks": "average_playtime_2weeks", "Median playtime two weeks": "median_playtime_2weeks",
        "Achievements": "achievements", "DLC count": "dlc_count", "Windows": "windows", "Mac": "mac", "Linux": "linux",
        "Header image": "header_image", "Website": "website", "Notes": "notes"})
    for a, b in (("Genres", "genres"), ("Categories", "categories"), ("Tags", "tags")):
        f[b] = f[a].map(lambda x: split(x, ","))
    for a, b in (("Developers", "developers"), ("Publishers", "publishers")):
        f[b] = f[a].map(lambda x: [x] if isinstance(x, str) else [])      # "Co., Ltd." 때문에 쉼표로 나누지 않음
    for a, b in (("Supported languages", "supported_languages"), ("Full audio languages", "full_audio_languages")):
        f[b] = f[a].map(lambda x: [y.strip(" '\"") for y in split(x.strip("[]"), ", ")] if isinstance(x, str) else [])
    f["votes"], f["meta_source"] = None, "fronkon"
    meta = pd.concat([h, f[hc + ["votes", "meta_source"]]], ignore_index=True)
    meta["release_date"] = pd.to_datetime(meta.release_date, errors="coerce", format="mixed")
    log(f"메타데이터 hubert {len(h):,} + fronkon에만 있는 앱 {len(f):,}")

    # 태그 투표 수: 최신 hubert에 없으면 10월 hubert에서
    old = pd.read_csv(zopen(Z_OCT, "data/raw/kaggle/hubertsidorowicz/steam_games.csv"), usecols=["app_id", "tags"])
    old_votes = {a: dict(zip(*p)) for a, p in zip(old.app_id, old.tags.map(parse_list)) if p[1]}
    new_votes = {a: dict(zip(t, v)) for a, t, v in zip(meta.app_id, meta.tags, meta.votes) if v}
    log(f"태그 투표 수: 최신 {len(new_votes):,}개, 10월에만 {len(set(old_votes) - set(new_votes)):,}개")

    g = s.merge(meta, on="app_id", how="outer", suffixes=("", "_m"))
    al = pd.read_csv(os.path.join(RAW, "static", "steam_applist_20261211.csv"), usecols=["app_id", "name"])
    g = g.merge(al.rename(columns={"name": "name_al"}), on="app_id", how="left").merge(extra_names(), on="app_id", how="outer")
    g = g.merge(igdb_players(), on="app_id", how="left").merge(age, on="app_id", how="left")
    g["in_store"] = g.in_store.astype("boolean").fillna(False).astype(bool)

    has_meta = g.meta_source.notna()
    g["info_source"] = "name_only"
    g.loc[has_meta, "info_source"] = "kaggle_" + g.meta_source[has_meta]
    g.loc[g.in_store, "info_source"] = "steam_store"
    g["name_en"] = g.name_m.fillna(g.name_al).fillna(g.name_x)
    g["name"] = g.name.fillna(g.name_en)
    g["release_date"] = pd.to_datetime(g.release_date, errors="coerce").fillna(g.release_date_m)

    aslist = lambda c: g[c].map(lambda x: x if isinstance(x, list) else [])
    g["genres"], g["categories"] = aslist("genres"), aslist("categories")
    for c in ("supported_languages", "full_audio_languages"):
        g[c] = aslist(c)
    for c in ("developers", "publishers"):
        st = g[c].map(lambda x: split(x, "|"))
        g[c] = [a or (b if isinstance(b, list) else []) for a, b in zip(st, g[c + "_m"])]

    # 멀티 여부: 상점 API 값, 없으면 Kaggle 카테고리 이름으로 (추천 후보 여부는 info_source로 구분)
    cat = g.categories.map("|".join)
    fb = {"is_multi": cat.map(lambda x: any(w in x for w in MULTI_WORDS)), "is_coop": cat.str.contains("Co-op", regex=False),
          "is_pvp": cat.str.contains("PvP", regex=False), "online_coop": cat.str.contains("Online Co-op", regex=False),
          "online_pvp": cat.str.contains("Online PvP", regex=False), "local_multi": cat.str.contains("Shared/Split Screen", regex=False)}
    for c, v in fb.items():
        g[c] = g[c].astype("boolean").where(g.in_store, v.where(cat != "").astype("boolean"))
    for c in ("is_free", "is_early_access", "coming_soon", "korean", "korean_audio", "korean_subtitles"):
        g[c] = g[c].astype("boolean")

    # 태그: 상점 API 상위 20개(중요한 순), 없으면 Kaggle 태그
    tl = pd.read_csv(os.path.join(RAW, "steam_store", "steam_tags.csv"))
    ko, en = dict(zip(tl.tagid, tl.name_ko)), dict(zip(tl.tagid, tl.name_en))
    by_en = {str(v).lower(): k for k, v in en.items()}
    g["tag_ids"] = g.tag_ids.map(lambda x: [int(t) for t in split(x, "|")])
    tags_en, tags_ko, src, rows = [], [], [], []
    for a, ids, mt in zip(g.app_id, g.tag_ids, g.tags):
        v = {**old_votes.get(a, {}), **new_votes.get(a, {})}
        v = {k.lower(): n for k, n in v.items()}
        if ids:
            pairs, so = [(t, en.get(t, str(t))) for t in ids], "steam_store"
        elif isinstance(mt, list) and mt:
            pairs, so = [(by_en.get(t.lower()), t) for t in mt], "kaggle"
        else:
            pairs, so = [], None
        tags_en.append([n for _, n in pairs]); tags_ko.append([ko.get(t, n) for t, n in pairs]); src.append(so)
        rows += [(a, r, t, n, ko.get(t, n), v.get(n.lower()), so, True) for r, (t, n) in enumerate(pairs, 1)]
        have = {n.lower() for _, n in pairs}      # 투표 기록에는 있지만 상위 20개에 없는 태그도 보존
        rows += [(a, None, by_en.get(k), en.get(by_en.get(k), k), ko.get(by_en.get(k), k), n, "kaggle", False)
                 for k, n in v.items() if k not in have]
    g["tags_en"], g["tags_ko"], g["tag_source"] = tags_en, tags_ko, src

    num = lambda c: pd.to_numeric(g[c], errors="coerce")
    g["price_usd"] = num("price")
    g["metacritic_score"] = num("metacritic_score").where(lambda x: x > 0)
    for c in ("type", "review_count", "percent_positive", "review_count_ko", "n_languages", "price_krw",
              "original_price_krw", "discount_pct", "positive", "negative", "recommendations", "peak_ccu",
              "average_playtime_forever", "median_playtime_forever", "average_playtime_2weeks",
              "median_playtime_2weeks", "achievements", "dlc_count", "required_age"):
        g[c] = num(c).round().astype("Int64")
    for c in ("windows", "mac", "linux"):
        g[c] = g[c].astype("boolean")
    g["type_name"] = g.type.map({0: "game", 2: "mod", 4: "dlc", 6: "software", 11: "music", 12: "playtest", 14: "other"})
    g["is_candidate"] = (g.in_store & (g.type == 0).fillna(False) & ~g.coming_soon.fillna(False)
                         & g.is_multi.fillna(False) & (g.review_count > 0).fillna(False)).astype(bool)
    g["website"] = g.website.where(~g.website.astype("string").str.contains(r"7656119\d{10}", na=False))   # 개인 프로필 주소 제외
    g = g.sort_values("review_count", ascending=False, na_position="last", kind="stable").reset_index(drop=True)

    cols = ["app_id", "name", "name_en", "info_source", "in_store", "type", "type_name", "is_candidate", "coming_soon",
            "is_early_access", "is_free", "release_date", "developers", "publishers",
            "genres", "categories", "tags_ko", "tags_en", "tag_source",
            "is_multi", "is_coop", "is_pvp", "online_coop", "online_pvp", "local_multi",
            "max_players", "max_online", "max_online_coop", "max_offline", "max_offline_coop", "max_players_platform", "igdb_id",
            "review_count", "percent_positive", "review_score", "review_count_ko", "positive", "negative", "recommendations",
            "korean", "korean_audio", "korean_subtitles", "n_languages", "supported_languages", "full_audio_languages",
            "price_krw", "original_price_krw", "discount_pct", "price_usd",
            "median_playtime_forever", "average_playtime_forever", "median_playtime_2weeks", "average_playtime_2weeks",
            "peak_ccu", "estimated_owners", "metacritic_score", "achievements", "dlc_count", "required_age",
            "windows", "mac", "linux", "header_image", "website"]
    assert g.app_id.is_unique
    save(g[cols], "01_games/games")

    t = pd.DataFrame(rows, columns=["app_id", "rank", "tag_id", "tag_en", "tag_ko", "votes", "source", "in_top20"])
    for c in ("rank", "tag_id", "votes"):
        t[c] = t[c].astype("Int64")
    save(t, "01_games/game_tags")
    save(tl.rename(columns={"tagid": "tag_id", "name_ko": "tag_ko", "name_en": "tag_en"}), "01_games/tag_names")
    a = pd.read_csv(os.path.join(RAW, "steam_store", "app_aliases.csv"), names=["app_id", "current_app_id"])
    save(a, "01_games/app_aliases")

    # 긴 글은 따로 (RAG 문서 재료)
    st = g[["app_id", "name", "short_description", "notes"]].rename(columns={"short_description": "short_description_store"})
    ht = pd.read_csv(zopen(Z_HUBERT, "steam_games.csv"), usecols=["app_id", "short_description", "about_the_game"])
    ft = pd.read_csv(zopen(Z_FRONKON, "games.csv"), usecols=["AppID", "About the game"]).rename(
        columns={"AppID": "app_id", "About the game": "about_f"})
    x = st.merge(ht, on="app_id", how="left").merge(ft, on="app_id", how="left")
    x["about_the_game"] = x.about_the_game.fillna(x.about_f)
    x = x.rename(columns={"short_description": "short_description_en", "notes": "content_notes"})
    x = x[["app_id", "name", "short_description_store", "short_description_en", "about_the_game", "content_notes"]]
    x = x[x.iloc[:, 2:].notna().any(axis=1)]
    save(x, "01_games/games_text")


# ---------------------------------------------------------------- 보유 게임 (팀 내부 전용)
def build_users():
    fu = pd.read_csv(os.path.join(RAW, "steam_owned", "users.csv")).assign(source_run="full")
    fo = pd.read_csv(os.path.join(RAW, "steam_owned", "owned.csv"))
    tu = pd.read_csv(glob.glob(os.path.join(RAW, "steam_owned_test", "users_*.csv"))[0])
    to = pd.read_csv(glob.glob(os.path.join(RAW, "steam_owned_test", "owned_*.csv"))[0])
    tu = tu[~tu.user_hash.isin(fu.user_hash)].assign(source_run="test", collected_at="2026-12-11T03:41:23+00:00")
    to = to[to.user_hash.isin(tu.user_hash)]
    u = pd.concat([fu, tu[[c for c in fu.columns if c in tu.columns]]], ignore_index=True)
    u["collected_at"] = pd.to_datetime(u.collected_at, utc=True)
    u = u.drop(columns="http")
    o = pd.concat([fo, to[fo.columns]], ignore_index=True)
    o["playtime_2weeks"] = o.playtime_2weeks.fillna(0).astype("int32")
    o = o.astype({"app_id": "int32", "playtime_forever": "int32"})
    st = u.set_index("user_hash").status
    o["playtime_known"] = (o.user_hash.map(st) == "ok")
    log(f"시험 수집에서 추가된 사용자 {len(tu)}, 보유 {len(to):,}행")
    save(u, "02_owned_internal/users")
    save(o, "02_owned_internal/owned_games")


# ---------------------------------------------------------------- 최근 리뷰 (10월 수집, 팀 내부 전용)
def build_reviews():
    z = zipfile.ZipFile(Z_OCT)
    rd = lambda n: pd.concat([pd.read_csv(z.open(f"data/raw/steam_api/{n}{x}.csv")) for x in ("", "_s0", "_s1", "_s2")],
                             ignore_index=True)
    r = rd("reviews")
    for c in ("timestamp_created", "timestamp_updated", "last_played", "window_start"):
        r[c] = pd.to_datetime(r[c].where(r[c] > 0), unit="s", utc=True)
    r["collected_at"] = pd.to_datetime(r.collected_at, utc=True)
    r["review_id"] = r.review_id.astype("int64")
    save(r.sort_values(["app_id", "timestamp_created"]), "03_reviews_internal/steam_reviews_2024_2026")
    w = rd("collection_log")
    for c in ("window_start", "window_end"):
        w[c] = pd.to_datetime(w[c], unit="s", utc=True)
    w["requested_at"] = pd.to_datetime(w.requested_at, utc=True)
    save(w, "03_reviews_internal/steam_reviews_windows")


# ---------------------------------------------------------------- Kozyriev (실험 학습, 같이 하는 게임 통계 보조)
def build_kozyriev():
    p = os.path.join(OUT, "04_kozyriev", "recommendations.parquet")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    types = {"app_id": pa.int32(), "helpful": pa.int32(), "funny": pa.int32(), "date": pa.date32(), "is_recommended": pa.bool_(),
             "hours": pa.float32(), "user_id": pa.int32(), "review_id": pa.int32()}
    w = None; n = 0; first = None
    with zopen(Z_KOZ, "recommendations.csv") as f:
        rd = pc.open_csv(f, read_options=pc.ReadOptions(block_size=64 << 20), convert_options=pc.ConvertOptions(column_types=types))
        for b in rd:
            w = w or pq.ParquetWriter(p, b.schema, compression="zstd", compression_level=9)
            first = first if first is not None else b.slice(0, 100).to_pandas()
            w.write_batch(b); n += b.num_rows
    w.close()
    save_preview(first, "04_kozyriev/recommendations")
    log(f"04_kozyriev/recommendations.parquet  {n:,}행 {os.path.getsize(p) / 1e6:.1f}MB")
    save(pd.read_csv(zopen(Z_KOZ, "users.csv")).astype("int32"), "04_kozyriev/users")
    g = pd.read_csv(zopen(Z_KOZ, "games.csv"), parse_dates=["date_release"])
    m = pd.read_json(zopen(Z_KOZ, "games_metadata.json"), lines=True, encoding="utf-8")
    save(g.merge(m, on="app_id", how="outer"), "04_kozyriev/games")


# ---------------------------------------------------------------- UCSD (가명 처리, 팀 내부 전용)
def build_ucsd():
    ids = {}
    num = lambda k: ids.setdefault(k, len(ids) + 1)
    U, A, P, W, users, lines = [], [], [], [], {}, 0
    with gzip.open(os.path.join(D, "australian_users_items.json.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            d = ast.literal_eval(line); u = num(d["user_id"]); lines += 1
            users[u] = d["items_count"]
            for it in d["items"]:
                U.append(u); A.append(int(it["item_id"])); P.append(it["playtime_forever"]); W.append(it["playtime_2weeks"])
    o = pd.DataFrame({"ucsd_user": U, "app_id": A, "playtime_forever": P, "playtime_2weeks": W}).astype("int32")
    del U, A, P, W
    n0 = len(o); o = o.drop_duplicates(); n1 = len(o)
    log(f"UCSD 보유: 원본 {lines:,}명 줄 / {n0:,}행 → 완전히 같은 행 제거 후 {len(users):,}명 / {n1:,}행, "
        f"(유저, 앱) 중복 남음 {o.duplicated(['ucsd_user', 'app_id']).sum()}")
    R = []
    with gzip.open(os.path.join(D, "australian_user_reviews.json.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            d = ast.literal_eval(line); u = num(d["user_id"])
            R += [(u, int(r["item_id"]), r["recommend"], r["posted"], r["last_edited"], r["helpful"], r["funny"]) for r in d["reviews"]]
    r = pd.DataFrame(R, columns=["ucsd_user", "app_id", "recommend", "posted", "last_edited", "helpful", "funny"])
    n0 = len(r); r = r.drop_duplicates()
    r.insert(4, "posted_date", pd.to_datetime(r.posted.str.extract(r"Posted (\w+ \d+, \d{4})")[0], format="%B %d, %Y", errors="coerce"))
    log(f"UCSD 리뷰: {n0:,}행 → {len(r):,}행, 연도 없는 날짜 {r.posted_date.isna().sum():,}")
    uu = pd.DataFrame({"ucsd_user": list(ids.values())})
    uu["items_count"] = uu.ucsd_user.map(users).astype("Int32")
    save(uu, "05_ucsd_internal/users"); save(o, "05_ucsd_internal/owned_games"); save(r, "05_ucsd_internal/reviews")


# ---------------------------------------------------------------- Mendeley 이력
def mend_lines(name):
    with open(os.path.join(MEND, f"application{name}.csv"), "rb") as f:
        b = f.read()
    try:
        t = b.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = b.decode("cp1252", "replace")
    return [r for r in csv.reader(io.StringIO(t)) if r]


def mendeley_info():
    out = []
    for r in mend_lines("Information")[1:]:
        r = r + [""] * (5 - len(r))
        out.append({"app_id": int(r[0]), "type": r[1], "name": ",".join(r[2:-2]), "release_date": r[-2], "free_to_play": r[-1]})
    return out


def build_history():
    d = pd.DataFrame(mendeley_info())
    for n, c in (("Developers", "developers"), ("Publishers", "publishers"), ("Genres", "genres"), ("Tags", "tags"),
                 ("Supportedlanguages", "supported_languages"), ("Packages", "packages")):
        v = {int(r[0]): [x.strip() for x in r[1:] if x.strip()] for r in mend_lines(n) if r[0].strip().isdigit()}
        d[c] = d.app_id.map(lambda a: v.get(a, []))
    save(d, "06_history/mendeley_games")
    opt = pc.ConvertOptions(timestamp_parsers=["%Y-%m-%d %H:%M"], column_types={
        "Time": pa.timestamp("s"), "Playercount": pa.float64()})
    sch = pa.schema([("app_id", pa.int32()), ("time", pa.timestamp("s")), ("player_count", pa.int32())])
    for part, rel in ((1, "player_counts_5min"), (2, "player_counts_1h")):
        z = zipfile.ZipFile(os.path.join(MEND, f"PlayerCountHistoryPart{part}.zip"))
        p = os.path.join(OUT, "06_history", rel + ".parquet"); n = 0; first = None
        names = sorted((x for x in z.namelist() if x.endswith(".csv")), key=lambda x: int(os.path.basename(x)[:-4]))
        with pq.ParquetWriter(p, sch, compression="zstd", compression_level=9, use_dictionary=["app_id"],
                              column_encoding={"time": "DELTA_BINARY_PACKED", "player_count": "DELTA_BINARY_PACKED"}) as w:
            for x in names:
                t = pc.read_csv(z.open(x), convert_options=opt)
                t = pa.table([pa.array([int(os.path.basename(x)[:-4])] * t.num_rows, pa.int32()), t["Time"],
                              t["Playercount"].cast(pa.int32())], schema=sch)
                w.write_table(t); n += t.num_rows                      # 게임마다 묶음 하나 → app_id로 골라 읽으면 빠름
                first = first if first is not None else t.slice(0, 100).to_pandas()
        save_preview(first, "06_history/" + rel)
        log(f"06_history/{rel}.parquet  게임 {len(names)}개 {n:,}행 {os.path.getsize(p) / 1e6:.1f}MB")
    z = zipfile.ZipFile(os.path.join(MEND, "PriceHistory.zip"))
    L = [pd.read_csv(z.open(x), parse_dates=["Date"]).assign(app_id=int(os.path.basename(x)[:-4]))
         for x in z.namelist() if x.endswith(".csv")]
    q = pd.concat(L, ignore_index=True).rename(columns={"Date": "date", "Initialprice": "initial_price", "Finalprice": "final_price", "Discount": "discount_pct"})
    save(q[["app_id", "date", "initial_price", "final_price", "discount_pct"]].sort_values(["app_id", "date"]), "06_history/price_history")


# ---------------------------------------------------------------- 플랫폼 매핑 재료
def build_mapping():
    s = lambda n, **k: pd.read_csv(os.path.join(RAW, "static", f"{n}_20261211.csv"), low_memory=False, **k)
    e = s("igdb_external_games", dtype={"uid": str})
    e["platform"] = e.source.map({1: "steam", 14: "twitch"})
    save(e.rename(columns={"game": "igdb_id", "uid": "external_id"})[["igdb_id", "platform", "external_id"]], "07_mapping/igdb_external_ids")
    g = s("igdb_games").rename(columns={"id": "igdb_id"})
    g["first_release_date"] = pd.to_datetime(g.first_release_date, unit="s", errors="coerce")
    save(g, "07_mapping/igdb_games")
    m = s("igdb_multiplayer_modes").drop(columns="id").rename(columns={"game": "igdb_id"})
    for c in ("platform", "onlinemax", "onlinecoopmax", "offlinemax", "offlinecoopmax"):
        m[c] = m[c].astype("Int64")
    save(m, "07_mapping/igdb_multiplayer_modes")
    save(s("twitch_top_games", dtype=str), "07_mapping/twitch_top_games")
    save(s("soop_categories", dtype=str), "07_mapping/soop_categories")
    a = s("steam_applist"); a["last_modified"] = pd.to_datetime(a.last_modified, unit="s", utc=True)
    save(a, "07_mapping/steam_applist")


STEPS = {"games": build_games, "users": build_users, "reviews": build_reviews, "kozyriev": build_kozyriev,
         "ucsd": build_ucsd, "history": build_history, "mapping": build_mapping}

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name in (sys.argv[1:] or STEPS):
        log(f"== {name}")
        STEPS[name]()
