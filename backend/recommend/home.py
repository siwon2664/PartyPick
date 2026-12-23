"""홈 묶음 (README 5.2): GET /api/v1/home → 뜨는 게임, 방금 할인 시작, 많이 고르는 게임.

Elasticsearch 연결·캐시·뜨는 게임 순위는 트렌드 앱 (B)의 것을 그대로 불러 써서 홈과 트렌드 화면의 순위가 같다.
"""
import logging

from django.views.decorators.http import require_GET

from trends import views as T

log = logging.getLogger(__name__)
ALERTS = "alerts"


def _sales(now, size=6):
    """최근 하루 안에 할인을 시작했고 아직 끝나지 않은 게임, 최근 순."""
    iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    r = T.es().search(index=ALERTS, size=size, ignore_unavailable=True, collapse={"field": "app_id"},
                      query={"bool": {"filter": [{"term": {"type": "sale_start"}},
                                                 {"range": {"detected_at": {"gte": f"{iso}||-1d"}}}],
                                      "must_not": [{"range": {"discount_end_at": {"lte": iso}}}]}},
                      sort=[{"detected_at": "desc"}, {"app_id": "asc"}])
    return [{"app_id": d["app_id"], "name": d.get("name"), "discount_pct": d.get("value"),
             "price_krw": d.get("price_krw"), "detected_at": T.S.kst_iso(T.parse_es_date(d["detected_at"]))}
            for d in (h["_source"] for h in r["hits"]["hits"])]


def _picks(size=5):
    """최근 7일 최종 선택이 많은 순. 선택만 있는 게임은 status가 없어서 status로 거르지 않는다 (README 4.6)."""
    r = T.es().search(index=T.STATS, size=size, source=["app_id", "name", "final_picks_7d"],
                      query={"range": {"final_picks_7d": {"gt": 0}}},
                      sort=[{"final_picks_7d": "desc"}, {"app_id": "asc"}])
    out = [{"app_id": d["app_id"], "name": d.get("name"), "final_picks_7d": d["final_picks_7d"]}
           for d in (h["_source"] for h in r["hits"]["hits"])]
    if out:
        return out
    # 12/23: Flink 집계 (final_picks_7d)가 비어 있으면 PostgreSQL user_event에서 직접 센다 (취소한 것 빼고, 누가 골랐는지는 안 내보냄)
    counts = {}
    for x in T._recent_picks(T.now_utc()):
        counts[x["app_id"]] = counts.get(x["app_id"], 0) + 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:size]
    return [{"app_id": a, "name": None, "final_picks_7d": n} for a, n in top]


def build():
    # 12/22: 최대 9개 (홈은 한 화면 5개씩). 평소 수준(calm)을 빼고도 남게 15개를 받는다
    t = T.cached(("trends", "1h", "all", 15), lambda: T.build_trends("1h", "all", 15))
    trending = [dict(g) for g in t["data"] if g["trend"]["status"] in ("hot", "stream", "players")][:9]   # 평소 수준(calm)은 뜨는 게임이 아님
    sales, picks = _sales(T.now_utc()), _picks()
    ids = sorted({g["app_id"] for g in trending + sales + picks})
    info = {}
    if ids:
        r = T.es().mget(index=T.GAMES, ids=[str(i) for i in ids], source=["name", "header_image"])
        info = {int(d["_id"]): d["_source"] for d in r["docs"] if d.get("found")}
    for g in trending + sales + picks:
        game = info.get(g["app_id"], {})
        g["name"] = game.get("name") or g["name"]
        g["header_image"] = game.get("header_image")
    return {"data": {"trending": trending, "sales": sales, "picks": picks},
            "meta": {k: t["meta"][k] for k in ("updated_at", "baseline", "delayed")}}


@require_GET
def home(request):
    try:
        return T.reply(T.cached(("home",), build))
    except Exception as e:
        log.warning("홈 조회 실패: %s", type(e).__name__)
        return T.error("SEARCH_UNAVAILABLE", "홈 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.", 503)
