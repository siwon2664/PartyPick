"""게임 상세 (README 5.2): GET /api/v1/games/{app_id} → 게임 정보, 지금 값, 추이 그래프, 가격 기록, 할인 시작 기록.

Elasticsearch 연결·캐시·추이 계산은 트렌드 앱 (B)의 것을 그대로 불러 써서 트렌드 화면과 값이 같다.
가격 기록은 Spark 일 집계 `game-daily` (12/20부터), 할인 시작은 Flink `alerts` (12/19부터)라 그 전 기록은 없다.
"""
import json
import logging
import time
import urllib.request
from datetime import timedelta

from django.views.decorators.http import require_GET

from trends import service as S
from trends import views as T

log = logging.getLogger(__name__)
INFO = ["app_id", "name", "name_en", "aliases", "description", "tags", "genres", "platforms", "languages", "release_date",
        "is_free", "korean", "online_coop", "online_pvp", "local_multi", "max_players", "review_count", "positive_ratio",
        "header_image", "price_krw", "discount_pct", "price_updated_at",
        "initial_krw", "discount_end_at"]   # 12/22 더함 (B 가격 흐름이 채움)
DAYS = 30
MEDIA_SEC = 24 * 3600     # 트레일러·스크린샷은 잘 안 바뀐다. 스팀 상점 API는 5분에 200번쯤까지라 하루 캐시
_media_cache = {}


def _live(app_id):
    """지금 값 (game-stats). 수집 대상이 아니면 None."""
    r = T.es().search(index=T.STATS, size=1, query={"term": {"app_id": app_id}})
    hits = r["hits"]["hits"]
    if not hits:
        return None
    d = hits[0]["_source"]
    return {"trend": S.trend_of(d, "all"), "platforms": S.platforms_of(d),
            "recent_positive_ratio": d.get("recent_positive_ratio"), "recent_reviews_30d": d.get("recent_reviews_30d"),
            "chat_per_min": d.get("chat_per_min"), "updated_at": S.kst_iso(T.parse_es_date(d.get("updated_at")))}


def _series(app_id, now):
    """1시간 (1분 60칸)과 30일 (하루 30칸) 추이. 트렌드 API와 같은 계산."""
    last = T.last_update()
    end = min(now, last) if last else now
    hour = S.fill_minutes(T.minute_points([app_id], end).get(app_id, []), end, "all")
    today = S.kst_today(now)
    ts = T.daily_points([app_id], "all", today, DAYS).get(app_id, {})
    daily = T.game_daily_points([app_id], "all", today, DAYS).get(app_id, {})
    out = {"1h": hour, "30d": S.fill_days(S.merge_daily(ts, daily), today, DAYS)}
    # 12/22 더함: 7일·30일을 모은 기록 (5분마다) 그대로에 가깝게 (20분·1시간 평균). 트렌드 API의 step=fine과 같은 계산
    for window, days in (("1d", 1), ("7d", 7), ("30d", DAYS)):   # 1d_fine (5분 칸)은 12/22 더함
        m = S.FINE_MINUTES[window]
        pts = T.fine_points([app_id], "all", end, days, m).get(app_id, {})
        out[f"{window}_fine"] = S.fill_fine(pts, end, days, m)
    return out


def _prices(app_id, now):
    """날짜별 최저가·최대 할인율 (game-daily), 오래된 날부터."""
    start = S.kst_today(now) - timedelta(days=DAYS - 1)
    r = T.es().search(index=T.DAILY, size=DAYS, ignore_unavailable=True, allow_no_indices=True,
                      source=["dt", "min_price_krw", "max_discount_pct"],
                      query={"bool": {"filter": [{"term": {"app_id": app_id}}, {"range": {"dt": {"gte": start.isoformat()}}}]}},
                      sort=[{"dt": "asc"}])
    return [{"at": d["dt"], "price_krw": d.get("min_price_krw"), "discount_pct": d.get("max_discount_pct")}
            for d in (h["_source"] for h in r["hits"]["hits"])]


def _sales(app_id):
    """이 게임의 할인 시작 기록, 최근 순."""
    r = T.es().search(index="alerts", size=20, ignore_unavailable=True,
                      query={"bool": {"filter": [{"term": {"app_id": app_id}}, {"term": {"type": "sale_start"}}]}},
                      sort=[{"detected_at": "desc"}])
    return [{"discount_pct": d.get("value"), "price_krw": d.get("price_krw"), "initial_krw": d.get("initial_krw"),
             "detected_at": S.kst_iso(T.parse_es_date(d["detected_at"])),
             "discount_end_at": S.kst_iso(T.parse_es_date(d.get("discount_end_at")))}
            for d in (h["_source"] for h in r["hits"]["hits"])]


def _media(app_id):
    """스팀 상점의 트레일러 (HLS)와 스크린샷. 스팀이 늦거나 막히면 None (상세의 다른 정보는 그대로 보인다)."""
    hit = _media_cache.get(app_id)
    if hit and time.monotonic() - hit[0] < MEDIA_SEC:
        return hit[1]
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&cc=kr&l=korean&filters=movies,screenshots"
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            d = (json.load(r).get(str(app_id)) or {}).get("data") or {}
    except Exception as e:
        log.warning("스팀 미디어 조회 실패: %s", type(e).__name__)
        return None
    value = {"movies": [{"name": m.get("name"), "thumbnail": m.get("thumbnail"), "hls": m.get("hls_h264")}
                        for m in d.get("movies", []) if m.get("hls_h264")][:8],
             "screenshots": [{"thumbnail": s.get("path_thumbnail"), "full": s.get("path_full")}
                             for s in d.get("screenshots", [])][:16]}
    _media_cache[app_id] = (time.monotonic(), value)
    return value


def build(app_id):
    doc = T.es().options(ignore_status=404).get(index=T.GAMES, id=str(app_id), source=INFO)
    if not doc.get("found"):
        return None
    now = T.now_utc()
    return {"data": {"game": doc["_source"], "live": _live(app_id), "series": _series(app_id, now),
                     "prices": _prices(app_id, now), "sales": _sales(app_id), "media": _media(app_id)}}


@require_GET
def game(request, app_id):
    try:
        body = T.cached(("game", app_id), lambda: build(app_id))
    except Exception as e:
        log.warning("게임 상세 조회 실패: %s", type(e).__name__)
        return T.error("SEARCH_UNAVAILABLE", "게임 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
    if body is None:
        return T.error("GAME_NOT_FOUND", "게임을 찾을 수 없어요.", 404)
    return T.reply(body)
