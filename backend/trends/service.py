"""트렌드 계산 규칙 (README 5.3 계약 ④). Elasticsearch 없이 시험할 수 있게 순수 함수로 둔다."""

from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UTC = timezone.utc
WINDOWS = {"1h", "1d", "7d", "30d"}   # 1d는 12/22 더함 (늘 5분 칸)
PLATFORMS = ("twitch", "chzzk", "soop")
PLATFORM_PARAMS = {"all", *PLATFORMS}
STATUS_ORDER = {"hot": 0, "stream": 1, "calm": 2}
HOT_VIEWER, HOT_PLAYER = 1.5, 1.2        # streaming/stats_logic.py와 같은 기준 (README 3.4)
MIN_BASE_VIEWERS = 20                    # streaming/stats_logic.py와 같음: 평소 시청자가 이보다 적으면 배율을 쓰지 않음 🔸
MINUTE_STALE = 600                       # 1h 추이: 이보다 오래된 값은 이어 쓰지 않고 null (수집이 멈춘 구간)
DELAYED_AFTER = 900                      # 마지막 수집이 15분을 넘으면 delayed
DEFAULT_LIMIT, MAX_LIMIT = 10, 50
SORTS = {"trend", "viewers", "players"}
RISE_MIN = 1.1                           # 급상승 목록에 넣는 최소 배율 (방송·동접 신호 중 하나) 🔸
RISE_MIN_CHANNELS = 3                    # 방송 신호는 지금 방송이 이만큼은 될 때만 🔸
RISE_MIN_PLAYERS = 300                   # 동접 신호는 지금 동접이 이만큼은 될 때만 🔸
PLAYERS_FRESH = 7200                     # 동접 신호는 2시간 안에 잰 값만 (하루 한 번 재는 게임의 옛 값 제외)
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
        raise QueryError("window는 1h, 1d, 7d, 30d 중 하나예요.")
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


def rise_of(t, top, now, players_at, players_yday=None):
    """상승 점수 (12/21). t: trend_of 결과, top: {"channels": 방송 수, "max": 1위 채널 시청자} 또는 None.

    - 방송 신호 `stream_rise`: 1위 채널 시청자를 빼고도 평소의 몇 배인가. 스트리머 한 명 때문에 오른 것은 여기서 빠진다.
      지금 방송이 3개보다 적으면 방송 신호를 쓰지 않는다 (방송 목록을 못 읽었으면 (top=None) 그대로 쓴다)
      평소 (= 지금 / viewer_ratio)는 trend_of가 이미 20명 이상만 남긴다
    - 동접 신호: player_ratio (평소 대비)와 어제 같은 시각 대비 (지금 동접 ÷ players_yday) 중 큰 것.
      동접 300명 이상이고 2시간 안에 잰 값만 (하루 한 번 재는 게임의 옛 값은 안 씀). 어제 값도 300명 이상일 때만.
      평소가 아직 1시간 평균이면 하루 종일 꾸준히 오른 게임은 1배로 보여서, 어제 같은 시각과도 비교한다 (12/21)
    상태: 둘 다 기준 (1.5배·1.2배)을 넘으면 hot, 아니면 기준 대비 더 큰 신호로 stream 또는 players.
    두 신호 모두 RISE_MIN 이하면 calm. `rise_ratio`는 상태를 정한 신호의 배율 (화면의 "평소의 N배")."""
    viewers, ratio = t["viewers_now"], t["viewer_ratio"]
    channels = top["channels"] if top else None
    top_v = min(top["max"] or 0, viewers or 0) if top else 0
    stream_rise = None
    if viewers and ratio and (channels is None or channels >= RISE_MIN_CHANNELS):
        stream_rise = round((viewers - top_v) / (viewers / ratio), 3)
    player_rise, player_basis, day_ratio = None, None, None
    pr, players = t["player_ratio"], t["players_now"]
    if (players or 0) >= RISE_MIN_PLAYERS and players_at is not None \
            and (now - players_at).total_seconds() <= PLAYERS_FRESH:
        if (players_yday or 0) >= RISE_MIN_PLAYERS:
            day_ratio = round(players / players_yday, 3)
        options = [(r, b) for r, b in ((pr, "baseline"), (day_ratio, "yesterday")) if r is not None]
        if options:
            player_rise, player_basis = max(options)
    signals = [(r / base, name, r) for r, base, name in
               ((stream_rise, HOT_VIEWER, "stream"), (player_rise, HOT_PLAYER, "players")) if r and r > RISE_MIN]
    if (stream_rise or 0) >= HOT_VIEWER and (player_rise or 0) >= HOT_PLAYER:
        score, status, rise = stream_rise / HOT_VIEWER, "hot", stream_rise
    elif signals:
        score, status, rise = max(signals)
    else:
        score, status, rise = 0, "calm", None
    basis = {"hot": "baseline", "stream": "baseline", "players": player_basis}.get(status)
    return {"status": status, "rise_ratio": rise, "rise_basis": basis, "stream_rise": stream_rise,
            "players_vs_yesterday": day_ratio, "channels_now": channels,
            "top_channel_share": round(top_v / viewers, 3) if top and viewers else None, "score": score}


def rank(docs, platform, limit=None, sort="trend", tops=None, now=None, yday=None):
    """sort=trend (급상승): 상승 점수가 있는 게임만, hot 먼저, 그다음 기준 대비 점수 높은 순 (rise_of).
    sort=viewers: 지금 시청자 많은 순 (플랫폼을 고르면 그 플랫폼 시청자). sort=players: 지금 스팀 동접 많은 순.

    tops: {app_id: {"channels", "max"}} 지금 방송 (live-streams). 모든 정렬에서 `trend`의 status를 rise_of로 다시 매긴다.
    viewers는 시청자가 있는 게임만, players는 동접이 있는 게임만. 플랫폼을 고르면 동접 신호는 쓰지 않는다. stale은 뺀다.
    limit이 None이면 다 준다."""
    tops, yday = tops or {}, yday or {}
    rows = []
    for d in docs:
        if d.get("status") == "stale":
            continue
        t = trend_of(d, platform)
        if platform != "all":
            t["player_ratio"] = None
        players_at = d.get("players_at")
        t.update(rise_of(t, tops.get(d["app_id"]), now or datetime.now(timezone.utc),
                         parse_utc(players_at[:19] + "Z") if players_at else None,
                         yday.get(d["app_id"]) if platform == "all" else None))
        if sort == "trend" and t["status"] == "calm":
            continue
        if sort == "viewers" and not t["viewers_now"]:
            continue
        if sort == "players" and not t["players_now"]:
            continue
        rows.append((d, t))
    if sort == "viewers":
        rows.sort(key=lambda x: (-x[1]["viewers_now"], x[0]["app_id"]))
    elif sort == "players":
        rows.sort(key=lambda x: (-x[1]["players_now"], x[0]["app_id"]))
    else:
        rows.sort(key=lambda x: (x[1]["status"] != "hot", -x[1]["score"], -(x[1]["viewers_now"] or 0), x[0]["app_id"]))
    for _, t in rows:
        t.pop("score", None)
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


# 12/22 더함: step=fine이면 7d·30d도 하루 칸 대신 모은 기록 (`game-stats-ts-*`, 5분마다)을 이 간격 평균으로 보여 준다.
# 동접 수집 간격 (51~550위 20분, 551~1000위 1시간)에 맞췄다. 그래프 폭보다 점이 많아지지 않게 더 잘게는 하지 않는다 🔸
FINE_MINUTES = {"1d": 5, "7d": 20, "30d": 60}   # 1d는 모은 간격 (5분) 그대로
WINDOW_DAYS = {"1d": 1, "7d": 7, "30d": 30}
STEPS = {"day", "fine"}


def parse_step(params):
    step = params.get("step", "day")
    if step not in STEPS:
        raise QueryError("step은 day나 fine이에요.")
    return step


def fine_slots(end, days, minutes):
    """end를 간격으로 내린 칸까지, days일 전부터 minutes 간격 칸 (UTC)."""
    sec = minutes * 60
    last = datetime.fromtimestamp(int(end.timestamp()) // sec * sec, UTC)
    n = days * 24 * 60 // minutes
    return [last - timedelta(minutes=minutes * (n - 1 - i)) for i in range(n)]


def fill_fine(points, end, days, minutes):
    """7d·30d 세밀한 추이. points: {칸 시작 (UTC): (평균 시청자, 평균 동접)}. 없는 칸은 null.

    모으기 전 구간 (앞쪽 빈 칸)은 잘라서, 모은 기록이 있는 곳부터 보여 준다. 중간에 빈 칸은 그대로 둔다 (수집이 멈춘 구간)."""
    out = []
    for slot in fine_slots(end, days, minutes):
        v, p = points.get(slot, (None, None))
        if not out and v is None and p is None:
            continue
        out.append({"at": kst_iso(slot), "viewers": round_or_none(v), "players": round_or_none(p)})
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
