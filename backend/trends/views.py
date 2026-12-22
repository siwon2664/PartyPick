"""트렌드 API (README 5.3 계약 ④). B (박상범)가 만들고 A의 화면이 읽는다.

GET /api/v1/trends?window=1h&platform=all&limit=10&sort=trend&on_sale=false&multi=false
  - 순위와 `trend`는 Elasticsearch `game-stats` (Flink 1분 집계)
  - sort: trend (급상승, 기본) · viewers (시청자 많은 순) · players (스팀 동접 많은 순, platform=all만)
  - 급상승은 상승 점수 (service.rise_of): 1위 채널을 뺀 시청자 배율과 스팀 동접 배율 중 큰 것. 1위 채널은 `live-streams`
  - on_sale=true는 지금 할인 중 (`games.discount_pct` > 0), multi=true는 멀티 게임만. 순위 앞 500개 안에서 거른다
  - `series`: 1h는 `game-stats-ts-*` (1분 간격 60칸). 7d·30d는 Spark 일 집계 `game-daily` (끝난 날, 12/20부터)이고,
    아직 배치가 돌지 않은 날 (오늘 등)만 `game-stats-ts-*`를 한국 날짜로 평균 낸 값. game-daily를 하루라도 쓰면 meta.source는 `game-daily`
  - window=1d (12/22 더함): 최근 하루를 `game-stats-ts-*` 5분 칸으로 (step과 상관없이 fine과 같은 모양).
  - step=fine (12/22 더함, 기본 day): 7d·30d `series`를 `game-stats-ts-*` 20분 (7d)·1시간 (30d) 평균으로. `at`은 칸 시작 시각 (+09:00),
    모으기 전 앞쪽 빈 칸은 자른다. 1h에는 영향 없음
GET /api/v1/trends/genres
  - `game-stats.players_now` × `games.genres`
GET /api/v1/live-streams?app_id=3241660&platform=all&limit=20
  - Elasticsearch `live-streams` (스팀 게임에 이어진 지금 방송, 5분마다). 시청자 많은 순. 성인 방송 (adult=true)은 뺀다
"""

import logging
import os
import time
from datetime import date, datetime, timedelta, timezone

from django.http import JsonResponse
from django.views.decorators.http import require_GET
from elasticsearch import Elasticsearch

from . import service as S

log = logging.getLogger(__name__)
STATS, TS, GAMES, DAILY, LIVE = "game-stats", "game-stats-ts-*", "games", "game-daily", "live-streams"
CACHE_SEC = 30
_cache = {}
_es = None


def es():
    global _es
    if _es is None:
        _es = Elasticsearch(os.environ.get("ES_URL", "http://127.0.0.1:9200"), request_timeout=10)
    return _es


def now_utc():
    return datetime.now(timezone.utc)


def reply(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False}, safe=False)


def error(code, message, status):
    return reply({"error": {"code": code, "message": message}}, status)


def cached(key, make):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SEC:
        return hit[1]
    value = make()
    _cache[key] = (time.monotonic(), value)
    return value


# ---------- Elasticsearch 읽기 ----------

def current_docs(platform, sort="trend"):
    """sort=players면 동접이 있는 게임, 아니면 (그 플랫폼) 시청자가 있는 게임. 많은 순으로 5,000개까지.
    급상승 (sort=trend, platform=all)에는 방송이 없어도 동접이 오른 게임을 더한다."""
    field = "players_now" if sort == "players" else "viewers_now" if platform == "all" else f"viewers.{platform}"
    should = [{"range": {field: {"gt": 0}}}]
    if sort == "trend" and platform == "all":       # 동접 신호 (평소·어제 대비)를 볼 게임: 동접 300명 이상 (12/21 약 1,000개)
        should.append({"range": {"players_now": {"gte": S.RISE_MIN_PLAYERS}}})
    r = es().search(index=STATS, size=5000, sort=[{field: {"order": "desc", "missing": "_last"}}], query={"bool": {
        "should": should, "minimum_should_match": 1, "must_not": [{"term": {"status": "stale"}}]}},
        aggs={"last": {"max": {"field": "updated_at"}}})
    docs = [h["_source"] for h in r["hits"]["hits"]]
    last = r["aggregations"]["last"].get("value_as_string")
    return docs, last


def last_update():
    r = es().search(index=STATS, size=0, aggs={"last": {"max": {"field": "updated_at"}}})
    text = r["aggregations"]["last"].get("value_as_string")
    return parse_es_date(text)


def parse_es_date(text):
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


GAME_FIELDS = ["name", "header_image", "tags", "price_krw", "discount_pct", "online_coop", "online_pvp", "local_multi",
               "max_players"]


def games(ids):
    if not ids:
        return {}
    r = es().mget(index=GAMES, ids=[str(i) for i in ids], source=GAME_FIELDS)
    return {int(d["_id"]): d["_source"] for d in r["docs"] if d.get("found")}


def names(ids):
    return {i: g.get("name") for i, g in games(ids).items()}


def minute_points(ids, end):
    """게임마다 [(ts, 문서)] 시각 순. 앞 값을 이을 수 있게 한 시간보다 10분 더 앞부터."""
    start = end - timedelta(minutes=70)
    r = es().search(index=TS, size=10000, ignore_unavailable=True, allow_no_indices=True,
                    query={"bool": {"filter": [{"terms": {"app_id": ids}},
                                               {"range": {"ts": {"gte": start.strftime("%Y-%m-%dT%H:%M:%SZ")}}}]}},
                    sort=[{"ts": "asc"}])
    out = {i: [] for i in ids}
    for h in r["hits"]["hits"]:
        s = h["_source"]
        out.setdefault(s["app_id"], []).append((S.parse_utc(s["ts"]), s))
    return out


def daily_points(ids, platform, today, days):
    """게임마다 {한국 날짜: (평균 시청자, 평균 동접)}."""
    field = "viewers_now" if platform == "all" else f"viewers.{platform}"
    start = today - timedelta(days=days - 1)
    r = es().search(index=TS, size=0, ignore_unavailable=True, allow_no_indices=True,
                    query={"bool": {"filter": [{"terms": {"app_id": ids}},
                                               {"range": {"ts": {"gte": start.isoformat(), "time_zone": "+09:00"}}}]}},
                    aggs={"app": {"terms": {"field": "app_id", "size": len(ids)}, "aggs": {
                        "day": {"date_histogram": {"field": "ts", "calendar_interval": "1d", "time_zone": "+09:00",
                                                   "format": "yyyy-MM-dd"},
                                "aggs": {"v": {"avg": {"field": field}}, "p": {"avg": {"field": "players_now"}}}}}}})
    out = {i: {} for i in ids}
    if not r.get("aggregations"):
        return out
    for b in r["aggregations"]["app"]["buckets"]:
        for d in b["day"]["buckets"]:
            if d["doc_count"]:
                out[int(b["key"])][datetime.strptime(d["key_as_string"], "%Y-%m-%d").date()] = (
                    d["v"]["value"], d["p"]["value"])
    return out


def fine_points(ids, platform, end, days, minutes):
    """게임마다 {칸 시작 (UTC): (평균 시청자, 평균 동접)}. `game-stats-ts-*` (5분마다)를 minutes 간격으로 평균."""
    field = "viewers_now" if platform == "all" else f"viewers.{platform}"
    start = S.fine_slots(end, days, minutes)[0]
    r = es().search(index=TS, size=0, ignore_unavailable=True, allow_no_indices=True,
                    query={"bool": {"filter": [{"terms": {"app_id": ids}},
                                               {"range": {"ts": {"gte": start.strftime("%Y-%m-%dT%H:%M:%SZ")}}}]}},
                    aggs={"app": {"terms": {"field": "app_id", "size": len(ids)}, "aggs": {
                        "t": {"date_histogram": {"field": "ts", "fixed_interval": f"{minutes}m", "min_doc_count": 1},
                              "aggs": {"v": {"avg": {"field": field}}, "p": {"avg": {"field": "players_now"}}}}}}})
    out = {i: {} for i in ids}
    if not r.get("aggregations"):
        return out
    for b in r["aggregations"]["app"]["buckets"]:
        for t in b["t"]["buckets"]:
            at = datetime.fromtimestamp(t["key"] / 1000, timezone.utc)
            out[int(b["key"])][at] = (t["v"]["value"], t["p"]["value"])
    return out


def game_daily_points(ids, platform, today, days):
    """게임마다 {한국 날짜: (평균 시청자, 평균 동접)} (Spark 일 집계)."""
    start = today - timedelta(days=days - 1)
    r = es().search(index=DAILY, size=len(ids) * days, ignore_unavailable=True, allow_no_indices=True,
                    source=["app_id", "dt", "players_avg"] + [f"viewers_avg_{p}" for p in ("twitch", "chzzk", "soop")],
                    query={"bool": {"filter": [{"terms": {"app_id": ids}},
                                               {"range": {"dt": {"gte": start.isoformat()}}}]}})
    out = {i: {} for i in ids}
    for h in r["hits"]["hits"]:
        d = h["_source"]
        out.setdefault(int(d["app_id"]), {})[date.fromisoformat(d["dt"])] = S.daily_value(d, platform)
    return out


def live_tops(platform):
    """게임마다 지금 방송 수와 1위 채널 시청자 ({app_id: {"channels", "max"}}). 실패하면 빈 값 (1위 채널을 빼지 않음)."""
    pick = [{"term": {"platform": platform}}] if platform != "all" else []
    try:
        r = es().search(index=LIVE, size=0, query={"bool": {"filter": pick + [{"exists": {"field": "app_id"}}]}},
                        aggs={"g": {"terms": {"field": "app_id", "size": 5000},
                                    "aggs": {"max": {"max": {"field": "viewer_count"}}}}})
        return {b["key"]: {"channels": b["doc_count"], "max": b["max"]["value"]}
                for b in r["aggregations"]["g"]["buckets"]}
    except Exception as e:
        log.warning("방송 1위 채널 조회 실패: %s", type(e).__name__)
        return {}


def players_yesterday(now):
    """어제 같은 시각 (±10분)의 동접 ({app_id: 그때 동접 중 가장 큰 값}). `game-stats-ts-*`. 실패하면 빈 값."""
    at = now - timedelta(hours=24)
    fmt = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        r = es().search(index=TS, size=0, ignore_unavailable=True, query={"bool": {"filter": [
            {"range": {"ts": {"gte": fmt(at - timedelta(minutes=10)), "lte": fmt(at + timedelta(minutes=10))}}},
            {"range": {"players_now": {"gte": S.RISE_MIN_PLAYERS}}}]}},
            aggs={"g": {"terms": {"field": "app_id", "size": 10000}, "aggs": {"p": {"max": {"field": "players_now"}}}}})
        return {b["key"]: b["p"]["value"] for b in r["aggregations"]["g"]["buckets"]}
    except Exception as e:
        log.warning("어제 동접 조회 실패: %s", type(e).__name__)
        return {}


def ts_index_names():
    return list(es().indices.get(index=TS, expand_wildcards="open", allow_no_indices=True))


# ---------- API ----------

def build_trends(window, platform, limit, sort="trend", on_sale=False, multi=False, step="day"):
    now = now_utc()
    docs, last_text = current_docs(platform, sort)
    last = parse_es_date(last_text) or last_update()
    tops = live_tops(platform)
    yday = players_yesterday(now) if platform == "all" else {}
    if on_sale or multi:
        pool = S.rank(docs, platform, S.FILTER_POOL, sort, tops, now, yday)
        info = games([d["app_id"] for d, _ in pool])
        top = [x for x in pool if S.keep(info.get(x[0]["app_id"]), on_sale, multi)][:limit]
    else:
        top = S.rank(docs, platform, limit, sort, tops, now, yday)
        info = games([d["app_id"] for d, _ in top])
    ids = [d["app_id"] for d, _ in top]
    if window == "1h":
        end = min(now, last) if last else now
        series = {i: S.fill_minutes(p, end, platform) for i, p in minute_points(ids, end).items()} if ids else {}
        source = "game-stats"
    elif step == "fine" or window == "1d":   # 1d는 하루 칸이 한 개뿐이라 늘 세밀한 추이
        end = min(now, last) if last else now
        days, minutes = S.WINDOW_DAYS[window], S.FINE_MINUTES[window]
        pts = fine_points(ids, platform, end, days, minutes) if ids else {}
        series = {i: S.fill_fine(pts.get(i, {}), end, days, minutes) for i in ids}
        source = "game-stats-ts"
    else:
        days = 7 if window == "7d" else 30
        today = S.kst_today(now)
        series, source = {}, "game-stats-ts"
        if ids:
            ts = daily_points(ids, platform, today, days)
            daily = game_daily_points(ids, platform, today, days)
            if any(daily.values()):
                source = "game-daily"
            series = {i: S.fill_days(S.merge_daily(ts.get(i, {}), daily.get(i, {})), today, days) for i in ids}
    data = [{"rank": n + 1, "app_id": d["app_id"], "name": info.get(d["app_id"], {}).get("name"),
             "header_image": info.get(d["app_id"], {}).get("header_image"),
             "tags": (info.get(d["app_id"], {}).get("tags") or [])[:3],
             "price_krw": info.get(d["app_id"], {}).get("price_krw"),
             "discount_pct": info.get(d["app_id"], {}).get("discount_pct"), "trend": t,
             # 12/21 더함: 분당 채팅 (Twitch 표본 채널 합, 수집기가 고른 채널에 없으면 null)과 센 채널 수
             "chat_per_min": d.get("chat_per_min"), "chat_channels": d.get("chat_channels"),
             "platforms": S.platforms_of(d), "series": series.get(d["app_id"], [])}
            for n, (d, t) in enumerate(top)]
    baseline = max(docs, key=lambda d: d.get("updated_at") or "").get("baseline") if docs else None
    meta = {"updated_at": S.kst_iso(last), "source": source, "window": window, "sort": sort, "baseline": baseline,
            "coverage_from": S.coverage_from(ts_index_names()), "delayed": S.is_delayed(last, now)}
    return {"data": data, "meta": meta}


@require_GET
def trends(request):
    try:
        window, platform, limit = S.parse_query(request.GET)
        sort, on_sale, multi = S.parse_rank_query(request.GET, platform)
        step = S.parse_step(request.GET)
    except S.QueryError as e:
        return error("INVALID_TREND_QUERY", str(e), 400)
    try:
        body = cached(("trends", window, platform, limit, sort, on_sale, multi, step),
                      lambda: build_trends(window, platform, limit, sort, on_sale, multi, step))
    except Exception as e:
        log.warning("트렌드 조회 실패: %s", type(e).__name__)
        return error("SEARCH_UNAVAILABLE", "트렌드를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
    return reply(body)


def build_genres():
    now = now_utc()
    players = {}
    r = es().search(index=STATS, size=10000, source=["app_id", "players_now"], query={"bool": {
        "filter": [{"range": {"players_now": {"gt": 0}}}], "must_not": [{"term": {"status": "stale"}}]}},
        aggs={"last": {"max": {"field": "updated_at"}},
              "viewers": {"filter": {"bool": {"must_not": [{"term": {"status": "stale"}}]}},
                          "aggs": {"sum": {"sum": {"field": "viewers_now"}}}}})
    for h in r["hits"]["hits"]:
        players[h["_source"]["app_id"]] = h["_source"]["players_now"]
    last = parse_es_date(r["aggregations"]["last"].get("value_as_string"))
    genres_of = {}
    ids = list(players)
    for i in range(0, len(ids), 2000):
        g = es().mget(index=GAMES, ids=[str(a) for a in ids[i:i + 2000]], source=["genres"])
        for d in g["docs"]:
            if d.get("found"):
                genres_of[int(d["_id"])] = d["_source"].get("genres") or []
    rows, total = S.genre_shares(players, genres_of)
    return {"data": rows, "meta": {"updated_at": S.kst_iso(last), "source": "game-stats", "players_total": total,
                                   # 12/22 시험: 지금 방송 시청자 합 (스팀 게임에 이어진 방송만)
                                   "viewers_total": int(((r["aggregations"].get("viewers") or {}).get("sum") or {}).get("value") or 0),
                                   "delayed": S.is_delayed(last, now)}}


@require_GET
def genres(request):
    try:
        body = cached(("genres",), build_genres)
    except Exception as e:
        log.warning("장르 비중 조회 실패: %s", type(e).__name__)
        return error("SEARCH_UNAVAILABLE", "장르 비중을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
    return reply(body)


def build_live(app_id, platform, limit):
    now = now_utc()
    pick = [{"term": {"platform": platform}}] if platform != "all" else []
    if app_id is not None:
        pick.append({"term": {"app_id": app_id}})
    r = es().search(index=LIVE, size=limit, track_total_hits=True,
                    query={"bool": {"must_not": [{"term": {"adult": True}}]}},   # 성인 방송은 빼고 (모름은 둠)
                    post_filter={"bool": {"filter": pick}},                        # 고른 것만 목록에, 갱신 시각은 전체로
                    sort=[{"viewer_count": {"order": "desc", "missing": "_last"}}, {"stream_id": "asc"}],
                    aggs={"last": {"max": {"field": "polled_at"}},
                          "picked": {"filter": {"bool": {"filter": [f for f in pick if "app_id" in f["term"]]}},
                                     "aggs": {"platform": {"terms": {"field": "platform", "size": 3}}}}})
    docs = [h["_source"] for h in r["hits"]["hits"]]
    name = names(sorted({d["app_id"] for d in docs if d.get("app_id")}))
    last = parse_es_date(r["aggregations"]["last"].get("value_as_string"))
    counts = {p: 0 for p in S.PLATFORMS}
    counts.update({b["key"]: b["doc_count"] for b in r["aggregations"]["picked"]["platform"]["buckets"]})
    return {"data": [S.live_item(d, name.get(d.get("app_id"))) for d in docs],
            "meta": {"updated_at": S.kst_iso(last), "source": "live-streams", "total": r["hits"]["total"]["value"],
                     "by_platform": counts, "delayed": S.is_delayed(last, now)}}


@require_GET
def live_streams(request):
    try:
        app_id, platform, limit = S.parse_live_query(request.GET)
    except S.QueryError as e:
        return error("INVALID_LIVE_QUERY", str(e), 400)
    try:
        body = cached(("live", app_id, platform, limit), lambda: build_live(app_id, platform, limit))
    except Exception as e:
        log.warning("방송 목록 조회 실패: %s", type(e).__name__)
        return error("SEARCH_UNAVAILABLE", "방송 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
    return reply(body)



# ---------- 12/22 시험: 추천 카드에 붙일 할인·지금 방송 값 ----------

@require_GET
def games_live(request):
    """GET /api/v1/games/live?ids=1,2,3 (최대 30개) → [{app_id, discount_pct, price_krw, viewers_now, players_now}]."""
    try:
        ids = [int(x) for x in request.GET.get("ids", "").split(",") if x.strip()][:30]
    except ValueError:
        return error("INVALID_IDS", "ids는 쉼표로 나눈 숫자예요.", 400)
    if not ids:
        return reply({"data": []})
    try:
        info = games(ids)
        r = es().mget(index=STATS, ids=[str(i) for i in ids], source=["viewers_now", "players_now", "status"])
        stats = {int(d["_id"]): d["_source"] for d in r["docs"] if d.get("found")}
    except Exception as e:
        log.warning("카드 값 조회 실패: %s", type(e).__name__)
        return error("SEARCH_UNAVAILABLE", "값을 불러오지 못했어요.", 503)
    out = []
    for i in ids:
        s = stats.get(i, {})
        fresh = s.get("status") != "stale"
        out.append({"app_id": i, "discount_pct": info.get(i, {}).get("discount_pct"), "price_krw": info.get(i, {}).get("price_krw"),
                    "viewers_now": s.get("viewers_now") if fresh else None, "players_now": s.get("players_now") if fresh else None})
    return reply({"data": out})


# ---------- 12/22 시험: 화면 오른쪽 '최근 소식' (할인 시작·방송 급상승·다른 사람이 고른 게임) ----------

def _recent_picks(now, days=7):
    """최근 7일 '이 게임으로 할게요' (final_pick) 중 나중에 취소하지 않은 것. 누가 골랐는지는 내보내지 않는다."""
    from events.models import UserEvent
    rows = list(UserEvent.objects.filter(created_at__gte=now - timedelta(days=days), type__in=("final_pick", "final_pick_cancel"))
                .order_by("created_at").values("type", "run_id", "app_id", "created_at"))
    live = {}
    for e in rows:   # 시간 순으로 보며 같은 추천 결과·같은 게임의 취소가 오면 지운다
        key = (e["run_id"], e["app_id"])
        if e["type"] == "final_pick":
            live[key] = e["created_at"]
        else:
            live.pop(key, None)
    return [{"kind": "pick", "app_id": app_id, "value": None, "at": at} for (_, app_id), at in live.items()]


@require_GET
def recent(request):
    """GET /api/v1/recent?limit=15 (최대 30) → 최근 일어난 일, 최근 순.

    [{kind: sale_start | surge | pick, app_id, name, value, at (+09:00)}]. value는 할인율 (0~1), 방송 시청자 배율, pick은 null.
    할인·급상승은 최근 하루 `alerts` (같은 게임·같은 종류는 최근 것만), pick은 최근 7일 고른 게임 (취소한 것 빼고)."""
    try:
        limit = min(max(int(request.GET.get("limit", 15)), 1), 30)
    except ValueError:
        return error("INVALID_LIMIT", "limit은 1~30 숫자예요.", 400)

    def build():
        now = now_utc()
        iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        r = es().search(index="alerts", size=limit * 3, ignore_unavailable=True,
                        query={"bool": {"filter": [{"terms": {"type": ["sale_start", "surge"]}},
                                                   {"range": {"detected_at": {"gte": f"{iso}||-1d"}}}]}},
                        sort=[{"detected_at": "desc"}, {"app_id": "asc"}])
        items, seen = [], set()
        for d in (h["_source"] for h in r["hits"]["hits"]):
            if (d.get("app_id"), d.get("type")) in seen:
                continue
            seen.add((d.get("app_id"), d.get("type")))
            items.append({"kind": d["type"], "app_id": d["app_id"], "value": d.get("value"), "at": parse_es_date(d["detected_at"]),
                          "name": d.get("name")})
        items += _recent_picks(now)
        items.sort(key=lambda x: x["at"], reverse=True)
        items = items[:limit]
        info = games([x["app_id"] for x in items]) if items else {}
        out = [{"kind": x["kind"], "app_id": x["app_id"], "name": info.get(x["app_id"], {}).get("name") or x.get("name"),
                "value": x["value"], "at": S.kst_iso(x["at"])} for x in items]
        return {"data": out}

    try:
        return reply(cached(("recent", limit), build))
    except Exception as e:
        log.warning("최근 소식 조회 실패: %s", type(e).__name__)
        return error("SEARCH_UNAVAILABLE", "최근 소식을 불러오지 못했어요.", 503)
