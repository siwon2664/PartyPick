"""트렌드 계산 규칙 (README 5.3 계약 ④). Elasticsearch 없이 시험할 수 있게 순수 함수로 둔다."""

from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
WINDOWS = {"1h", "7d", "30d"}
PLATFORMS = ("twitch", "chzzk", "soop")
PLATFORM_PARAMS = {"all", *PLATFORMS}
STATUS_ORDER = {"hot": 0, "stream": 1, "calm": 2}
HOT_VIEWER, HOT_PLAYER = 1.5, 1.2        # streaming/stats_logic.py와 같은 기준 (README 3.4)
MIN_BASE_VIEWERS = 20                    # streaming/stats_logic.py와 같음: 평소 시청자가 이보다 적으면 배율을 쓰지 않음 🔸
MINUTE_STALE = 600                       # 1h 추이: 이보다 오래된 값은 이어 쓰지 않고 null (수집이 멈춘 구간)
DELAYED_AFTER = 900                      # 마지막 수집이 15분을 넘으면 delayed
DEFAULT_LIMIT, MAX_LIMIT = 10, 50
SORTS = {"trend", "viewers", "players"}
FILTER_POOL = 500                        # 할인·멀티로 거를 때 순위 앞에서부터 이만큼만 게임 정보를 본다

# 스팀 장르 → 화면 이름. 장르가 아닌 것 (앞서 해보기, 무료)과 소프트웨어 분류는 장르 비중에서 뺀다 🔸
GENRE_KO = {"Action": "액션", "Adventure": "어드벤처", "Casual": "캐주얼", "Indie": "인디", "RPG": "RPG",
            "Simulation": "시뮬레이션", "Strategy": "전략", "Sports": "스포츠", "Racing": "레이싱",
            "Massively Multiplayer": "대규모 멀티플레이어"}


class QueryError(ValueError):
    pass


def parse_query(params):
    """window, platform, limit. 다른 값이면 QueryError (→ 400 INVALID_TREND_QUERY)."""
    window = params.get("window", "1h")
    platform = params.get("platform", "all")
    raw_limit = params.get("limit", str(DEFAULT_LIMIT))
    if window not in WINDOWS:
        raise QueryError("window는 1h, 7d, 30d 중 하나예요.")
    if platform not in PLATFORM_PARAMS:
        raise QueryError("platform은 all, twitch, chzzk, soop 중 하나예요.")
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        raise QueryError("limit은 1~50 사이 숫자예요.") from None
    if not 1 <= limit <= MAX_LIMIT:
        raise QueryError("limit은 1~50 사이 숫자예요.")
    return window, platform, limit


# ---------- 방송 목록 (GET /api/v1/live-streams) ----------

LIVE_DEFAULT_LIMIT, LIVE_MAX_LIMIT = 20, 50


def parse_live_query(params):
    """app_id (없으면 전체), platform, limit (기본 20, 최대 50). 다른 값이면 QueryError (→ 400 INVALID_LIVE_QUERY)."""
    platform = params.get("platform", "all")
    if platform not in PLATFORM_PARAMS:
        raise QueryError("platform은 all, twitch, chzzk, soop 중 하나예요.")
    app_id = params.get("app_id")
    if app_id not in (None, ""):
        try:
            app_id = int(app_id)
        except ValueError:
            raise QueryError("app_id는 숫자예요.") from None
        if app_id <= 0:
            raise QueryError("app_id는 숫자예요.")
    else:
        app_id = None
    try:
        limit = int(params.get("limit", LIVE_DEFAULT_LIMIT))
    except (TypeError, ValueError):
        raise QueryError("limit은 1~50 사이 숫자예요.") from None
    if not 1 <= limit <= LIVE_MAX_LIMIT:
        raise QueryError("limit은 1~50 사이 숫자예요.")
    return app_id, platform, limit


def stream_url(doc):
    """방송을 볼 주소. 채널 값이 없으면 (12/20 전에 받은 방송) null."""
    ch, sid = doc.get("channel_id"), doc.get("stream_id")
    if not ch:
        return None
    return {"twitch": f"https://www.twitch.tv/{ch}",
            "chzzk": f"https://chzzk.naver.com/live/{ch}",
            "soop": f"https://play.sooplive.co.kr/{ch}/{sid}" if sid else None}.get(doc.get("platform"))


def live_item(doc, name):
    started = doc.get("started_at")
    return {"platform": doc.get("platform"), "stream_id": doc.get("stream_id"), "app_id": doc.get("app_id"),
            "name": name, "category_name": doc.get("category_name"), "title": doc.get("title"),
            "channel_id": doc.get("channel_id"), "channel_name": doc.get("channel_name"),
            "viewer_count": doc.get("viewer_count"), "language": doc.get("language"),
            "started_at": kst_iso(parse_utc(started)) if started else None,
            "thumbnail_url": doc.get("thumbnail_url"), "url": stream_url(doc)}


def parse_utc(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def kst_iso(dt):
    return dt.astimezone(KST).isoformat(timespec="seconds") if dt else None


def status_of(viewer_ratio, player_ratio):
    if viewer_ratio is not None and viewer_ratio >= HOT_VIEWER:
        return "hot" if player_ratio is not None and player_ratio >= HOT_PLAYER else "stream"
    return "calm"


def usable_ratio(viewers, ratio):
    """평소 (= 지금 / 배율)가 20명 이상일 때만 배율을 쓴다. 전체 보기의 viewer_ratio와 같은 규칙."""
    if ratio is None or not viewers or viewers / ratio < MIN_BASE_VIEWERS:
        return None
    return ratio


def trend_of(doc, platform):
    """game-stats 문서 → 카드의 `trend`. 플랫폼을 고르면 그 플랫폼의 시청자와 배율로 상태를 다시 매긴다.

    플랫폼별 원래 배율은 `platforms`에 그대로 있다."""
    if platform == "all":
        viewers, ratio, status = doc.get("viewers_now"), doc.get("viewer_ratio"), doc.get("status")
    else:
        viewers = (doc.get("viewers") or {}).get(platform)
        ratio = usable_ratio(viewers, (doc.get("viewer_ratios") or {}).get(platform))
        status = status_of(ratio, doc.get("player_ratio"))
    return {"status": status, "viewers_now": viewers, "players_now": doc.get("players_now"),
            "viewer_ratio": ratio, "player_ratio": doc.get("player_ratio")}


def platforms_of(doc):
    v, r = doc.get("viewers") or {}, doc.get("viewer_ratios") or {}
    return [{"platform": p, "viewers_now": v.get(p), "viewer_ratio": r.get(p)} for p in PLATFORMS]


def parse_rank_query(params, platform):
    """sort (trend 기본·viewers·players), on_sale, multi (true면 거름). 다른 값이면 QueryError.

    players는 스팀 동접이라 플랫폼과 상관이 없어 platform=all일 때만 받는다."""
    sort = params.get("sort", "trend")
    if sort not in SORTS:
        raise QueryError("sort는 trend, viewers, players 중 하나예요.")
    if sort == "players" and platform != "all":
        raise QueryError("동접 순 (sort=players)은 platform=all일 때만 볼 수 있어요.")
    flags = []
    for key in ("on_sale", "multi"):
        v = params.get(key, "false")
        if v not in ("true", "false"):
            raise QueryError(f"{key}는 true나 false예요.")
        flags.append(v == "true")
    return sort, flags[0], flags[1]


def rank(docs, platform, limit=None, sort="trend"):
    """sort=trend: `hot` → `stream` → `calm`, 같은 상태면 viewer_ratio 높은 순 (계약 ④). 배율이 같거나 없으면 시청자 많은 순.
    sort=viewers: 지금 시청자 많은 순 (플랫폼을 고르면 그 플랫폼 시청자). sort=players: 지금 스팀 동접 많은 순.

    trend·viewers는 지금 시청자가 있는 게임만, players는 지금 동접이 있는 게임만. stale은 뺀다. limit이 None이면 다 준다."""
    rows = []
    for d in docs:
        if d.get("status") == "stale":
            continue
        t = trend_of(d, platform)
        if not (t["players_now"] if sort == "players" else t["viewers_now"]):
            continue
        rows.append((d, t))
    if sort == "viewers":
        rows.sort(key=lambda x: (-x[1]["viewers_now"], x[0]["app_id"]))
    elif sort == "players":
        rows.sort(key=lambda x: (-x[1]["players_now"], x[0]["app_id"]))
    else:
        rows.sort(key=lambda x: (STATUS_ORDER.get(x[1]["status"], 3),
                                 -(x[1]["viewer_ratio"] if x[1]["viewer_ratio"] is not None else -1),
                                 -x[1]["viewers_now"], x[0]["app_id"]))
    return rows if limit is None else rows[:limit]


def is_multi(game):
    """온라인 협동·대전, 같은 화면 멀티 중 하나가 있거나 최대 인원이 2명 이상. 게임 정보가 없으면 False."""
    if not game:
        return False
    return any(game.get(k) for k in ("online_coop", "online_pvp", "local_multi")) or (game.get("max_players") or 0) >= 2


def is_on_sale(game):
    return bool(game) and (game.get("discount_pct") or 0) > 0


def keep(game, on_sale, multi):
    return (not on_sale or is_on_sale(game)) and (not multi or is_multi(game))


def minute_slots(end):
    """끝 시각 (분 단위로 내림)까지 1분 간격 60칸."""
    end = end.replace(second=0, microsecond=0)
    return [end - timedelta(minutes=59 - i) for i in range(60)]


def fill_minutes(points, end, platform):
    """1h 추이. points: [(ts, game-stats-ts 문서)] 시각 순. 칸마다 그 시각까지의 가장 늦은 값을 쓴다.

    값은 5분마다 들어오므로 사이 칸은 앞 값을 잇는다. 10분보다 오래된 값은 잇지 않고 null (수집이 멈춘 구간)."""
    out, j, last = [], 0, None
    for slot in minute_slots(end):
        while j < len(points) and points[j][0] <= slot:
            last = points[j]
            j += 1
        if last is None or (slot - last[0]).total_seconds() > MINUTE_STALE:
            out.append({"at": kst_iso(slot), "viewers": None, "players": None})
            continue
        doc = last[1]
        viewers = doc.get("viewers_now") if platform == "all" else (doc.get("viewers") or {}).get(platform)
        out.append({"at": kst_iso(slot), "viewers": viewers, "players": doc.get("players_now")})
    return out


def day_slots(today, days):
    return [today - timedelta(days=days - 1 - i) for i in range(days)]


def fill_days(daily, today, days):
    """7d·30d 추이. daily: {date: (평균 시청자, 평균 동접)}. 없는 날은 null."""
    out = []
    for d in day_slots(today, days):
        v, p = daily.get(d, (None, None))
        out.append({"at": d.isoformat(), "viewers": round_or_none(v), "players": round_or_none(p)})
    return out


def daily_value(doc, platform):
    """game-daily 문서 하나 → (평균 시청자, 평균 동접). all은 세 플랫폼을 더하되 모르는 (null) 플랫폼은 뺀다."""
    if platform == "all":
        vs = [doc.get(f"viewers_avg_{p}") for p in ("twitch", "chzzk", "soop")]
        vs = [v for v in vs if v is not None]
        v = sum(vs) if vs else None
    else:
        v = doc.get(f"viewers_avg_{platform}")
    return v, doc.get("players_avg")


def merge_daily(from_ts, from_daily):
    """날짜별 값 합치기. Spark 일 집계 (끝난 날)가 있으면 그것을, 없으면 (오늘, 아직 배치 전) 1분 기록 평균을 쓴다."""
    out = dict(from_ts)
    out.update(from_daily)
    return out


def round_or_none(x):
    return None if x is None else int(round(x))


def kst_today(now):
    return now.astimezone(KST).date()


def is_delayed(last_update, now):
    return last_update is None or (now - last_update).total_seconds() > DELAYED_AFTER


def coverage_from(index_names, prefix="game-stats-ts-"):
    """가장 이른 game-stats-ts-YYYY.MM.DD 색인 날짜 → 'YYYY-MM-DD'. 없으면 None."""
    days = sorted(n[len(prefix):] for n in index_names if n.startswith(prefix))
    if not days:
        return None
    y, m, d = days[0].split(".")
    return date(int(y), int(m), int(d)).isoformat()


def genre_shares(players, genres_of):
    """players: {app_id: players_now}, genres_of: {app_id: [스팀 장르]} → 장르별 지금 접속자와 비중.

    share는 동접이 있는 모든 게임의 합 대비 (게임 하나가 장르 여럿이면 각 장르에 더해서 합이 1을 넘을 수 있음)."""
    total = sum(v for v in players.values() if v)
    by_genre = {}
    for app, v in players.items():
        if not v:
            continue
        for g in set(genres_of.get(app) or []):
            if g in GENRE_KO:
                by_genre[g] = by_genre.get(g, 0) + v
    rows = [{"genre": GENRE_KO[g], "genre_en": g, "players_now": n, "share": round(n / total, 4) if total else None}
            for g, n in by_genre.items()]
    return sorted(rows, key=lambda r: -r["players_now"]), total
