"""트렌드 API 시험. Elasticsearch 없이 돈다.

    cd backend && python -X utf8 manage.py test trends
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from . import service as S
from . import views

UTC = timezone.utc
NOW = datetime(2026, 12, 19, 12, 3, 20, tzinfo=UTC)


def doc(app, viewers, ratio, status="calm", players=None, pr=None, ratios=None, per=None, at="2026-12-19T12:00:00Z"):
    return {"app_id": app, "viewers_now": viewers, "viewer_ratio": ratio, "status": status, "players_now": players,
            "player_ratio": pr, "viewers": per or {"twitch": viewers, "chzzk": None, "soop": None},
            "viewer_ratios": ratios or {"twitch": ratio, "chzzk": None, "soop": None}, "baseline": "1h",
            "updated_at": at}


class QueryTest(SimpleTestCase):
    def test_defaults_and_bad_values(self):
        self.assertEqual(S.parse_query({}), ("1h", "all", 10))
        self.assertEqual(S.parse_query({"window": "30d", "platform": "soop", "limit": "50"}), ("30d", "soop", 50))
        for bad in ({"window": "1d"}, {"platform": "youtube"}, {"limit": "0"}, {"limit": "51"}, {"limit": "x"}):
            with self.assertRaises(S.QueryError):
                S.parse_query(bad)


class RankTest(SimpleTestCase):
    def test_order(self):
        docs = [doc(1, 100, 1.1), doc(2, 50, 3.0, "stream"), doc(3, 10, 1.6, "hot", pr=1.3),
                doc(4, 999, None), doc(5, 200, 1.1), doc(6, 0, 9.0, "stream"), doc(7, 5, 2.0, "stale")]
        self.assertEqual([d["app_id"] for d, _ in S.rank(docs, "all", 10)], [3, 2, 5, 1, 4])
        self.assertEqual(len(S.rank(docs, "all", 2)), 2)

    def test_platform_restatus(self):
        d = doc(1, 300, 1.2, per={"twitch": 100, "chzzk": 200, "soop": 0},
                ratios={"twitch": 1.0, "chzzk": 1.8, "soop": None}, pr=1.3)
        t = S.trend_of(d, "chzzk")
        self.assertEqual((t["viewers_now"], t["viewer_ratio"], t["status"]), (200, 1.8, "hot"))
        small = doc(2, 4, 5.3, per={"twitch": 0, "chzzk": 4, "soop": None},
                    ratios={"twitch": None, "chzzk": 5.333, "soop": None}, pr=1.4)
        t = S.trend_of(small, "chzzk")                         # 평소 0.75명 → 배율을 쓰지 않음
        self.assertEqual((t["viewer_ratio"], t["status"]), (None, "calm"))
        self.assertEqual(S.platforms_of(small)[1]["viewer_ratio"], 5.333)
        self.assertEqual(S.rank([d], "soop", 10), [])          # 그 플랫폼에 방송 없음


class SeriesTest(SimpleTestCase):
    def test_minutes_carry_and_gap(self):
        end = datetime(2026, 12, 19, 12, 3, tzinfo=UTC)
        pts = [(end - timedelta(minutes=58), doc(1, 10, None)), (end - timedelta(minutes=53), doc(1, 20, None)),
               (end - timedelta(minutes=3), doc(1, 0, None, players=5))]
        s = S.fill_minutes(pts, end, "all")
        self.assertEqual(len(s), 60)
        self.assertEqual(s[0]["at"], "2026-12-19T20:04:00+09:00")
        self.assertEqual([x["viewers"] for x in s[:7]], [None, 10, 10, 10, 10, 10, 20])
        self.assertIsNone(s[30]["viewers"])                        # 10분 넘게 값 없음 → null
        self.assertEqual((s[-1]["viewers"], s[-1]["players"]), (0, 5))  # 0은 0

    def test_days(self):
        s = S.fill_days({date(2026, 12, 19): (10.4, None)}, date(2026, 12, 20), 7)
        self.assertEqual([x["at"] for x in s][-2:], ["2026-12-19", "2026-12-20"])
        self.assertEqual(s[-2], {"at": "2026-12-19", "viewers": 10, "players": None})
        self.assertEqual(s[-1]["viewers"], None)

    def test_meta_helpers(self):
        self.assertEqual(S.coverage_from(["game-stats-ts-2026.12.20", "game-stats-ts-2026.12.19"]), "2026-12-19")
        self.assertIsNone(S.coverage_from([]))
        self.assertFalse(S.is_delayed(NOW - timedelta(minutes=14), NOW))
        self.assertTrue(S.is_delayed(NOW - timedelta(minutes=16), NOW))
        self.assertEqual(S.kst_iso(NOW), "2026-12-19T21:03:20+09:00")

    def test_genres(self):
        rows, total = S.genre_shares({1: 300, 2: 100, 3: 0}, {1: ["Action", "Early Access"], 2: ["Action", "RPG"]})
        self.assertEqual(total, 400)
        self.assertEqual(rows[0], {"genre": "액션", "genre_en": "Action", "players_now": 400, "share": 1.0})
        self.assertEqual([r["genre_en"] for r in rows], ["Action", "RPG"])  # 앞서 해보기는 뺌


class FakeES:
    """views가 부르는 Elasticsearch 함수만 흉내 낸다."""

    def __init__(self, docs):
        self.docs = docs

    def search(self, index, size=0, query=None, aggs=None, **kw):
        if index == views.STATS:
            return {"hits": {"hits": [{"_source": d} for d in self.docs] if size else []},
                    "aggregations": {"last": {"value_as_string": "2026-12-19T12:00:00.000Z"}}}
        if index == views.LIVE:
            self.live_kw = {**kw, "query": query}
            return {"hits": {"total": {"value": 2}, "hits": [{"_source": s} for s in LIVE_DOCS]},
                    "aggregations": {"last": {"value_as_string": "2026-12-19T11:55:00.000Z"},
                                     "picked": {"platform": {"buckets": [{"key": "chzzk", "doc_count": 1},
                                                                         {"key": "soop", "doc_count": 1}]}}}}
        if index == views.DAILY:  # Spark 일 집계: 12/18만 있음 (12/19는 아직 배치 전)
            return {"hits": {"hits": [{"_source": {"app_id": 3241660, "dt": "2026-12-18", "viewers_avg_twitch": 30.0,
                                                   "viewers_avg_chzzk": 10.0, "viewers_avg_soop": None,
                                                   "players_avg": 12000.4}}]}}
        if aggs:  # 7d
            return {"aggregations": {"app": {"buckets": [{"key": 3241660, "day": {"buckets": [
                {"key_as_string": "2026-12-19", "doc_count": 3, "v": {"value": 20.0}, "p": {"value": 15000.0}}]}}]}}}
        return {"hits": {"hits": [{"_source": {**self.docs[0], "ts": "2026-12-19T12:00:00Z"}}]}}

    def mget(self, index, ids, source):
        return {"docs": [{"_id": i, "found": True, "_source": {"name": "R.E.P.O.", "genres": ["Action"]}} for i in ids]}

    @property
    def indices(self):
        class I:
            def get(self, **kw):
                return {"game-stats-ts-2026.12.19": {}}
        return I()


LIVE_DOCS = [
    {"platform": "chzzk", "stream_id": "22857945", "category_id": "Lost_Ark", "category_name": "로스트아크",
     "title": "t1", "viewer_count": 8062, "language": None, "started_at": "2026-12-19T03:44:16Z",
     "polled_at": "2026-12-19T11:55:00Z", "app_id": 3241660, "channel_id": "c395", "channel_name": "방송인",
     "thumbnail_url": "https://y/image_480.jpg", "adult": False},
    {"platform": "soop", "stream_id": "299", "category_id": "1", "category_name": "R", "title": "t2",
     "viewer_count": 100, "language": None, "started_at": None, "polled_at": "2026-12-19T11:55:00Z",
     "app_id": 3241660},   # 12/20 전에 받은 방송: 채널 값 없음
]


class LiveTest(SimpleTestCase):
    def test_query(self):
        self.assertEqual(S.parse_live_query({}), (None, "all", 20))
        self.assertEqual(S.parse_live_query({"app_id": "730", "platform": "soop", "limit": "50"}), (730, "soop", 50))
        for bad in ({"app_id": "x"}, {"app_id": "-1"}, {"platform": "youtube"}, {"limit": "0"}, {"limit": "51"}):
            with self.assertRaises(S.QueryError):
                S.parse_live_query(bad)

    def test_urls(self):
        self.assertEqual(S.stream_url({"platform": "twitch", "channel_id": "abc"}), "https://www.twitch.tv/abc")
        self.assertEqual(S.stream_url({"platform": "chzzk", "channel_id": "c39"}), "https://chzzk.naver.com/live/c39")
        self.assertEqual(S.stream_url({"platform": "soop", "channel_id": "bj", "stream_id": "2"}),
                         "https://play.sooplive.co.kr/bj/2")
        self.assertIsNone(S.stream_url({"platform": "soop", "stream_id": "2"}))


class GameDailyTest(SimpleTestCase):
    def test_daily_value_all_skips_unknown_platform(self):
        doc = {"viewers_avg_twitch": 100.0, "viewers_avg_chzzk": None, "viewers_avg_soop": 20.0, "players_avg": 5.0}
        self.assertEqual(S.daily_value(doc, "all"), (120.0, 5.0))
        self.assertEqual(S.daily_value(doc, "chzzk"), (None, 5.0))   # 모름은 0이 아니라 null
        self.assertEqual(S.daily_value({"players_avg": None}, "all"), (None, None))

    def test_merge_prefers_game_daily(self):
        d1, d2 = date(2026, 12, 19), date(2026, 12, 20)
        got = S.merge_daily({d1: (1, 1), d2: (2, 2)}, {d1: (10, 10)})
        self.assertEqual(got, {d1: (10, 10), d2: (2, 2)})


@override_settings(ROOT_URLCONF="trends.urls")
class ApiTest(SimpleTestCase):
    def setUp(self):
        views._cache.clear()
        d = doc(3241660, 23, 1.6, "stream", players=15771, pr=1.08)
        self.fake = FakeES([d])
        self.patches = [patch.object(views, "es", lambda: self.fake), patch.object(views, "now_utc", lambda: NOW)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_trends_1h(self):
        r = self.client.get("/api/v1/trends?window=1h&limit=5")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        item = body["data"][0]
        self.assertEqual((item["rank"], item["app_id"], item["name"]), (1, 3241660, "R.E.P.O."))
        self.assertEqual(item["trend"]["status"], "stream")
        self.assertEqual(len(item["series"]), 60)
        self.assertEqual(item["series"][-1]["viewers"], 23)
        self.assertEqual(body["meta"], {"updated_at": "2026-12-19T21:00:00+09:00", "source": "game-stats",
                                        "window": "1h", "baseline": "1h", "coverage_from": "2026-12-19",
                                        "delayed": False})

    def test_trends_7d(self):
        body = self.client.get("/api/v1/trends?window=7d").json()
        s = body["data"][0]["series"]
        self.assertEqual(len(s), 7)
        self.assertEqual(s[-1], {"at": "2026-12-19", "viewers": 20, "players": 15000})   # 오늘: 1분 기록 평균
        self.assertEqual(s[-2], {"at": "2026-12-18", "viewers": 40, "players": 12000})   # 끝난 날: game-daily
        self.assertEqual(s[0]["viewers"], None)                                            # 없는 날은 null
        self.assertEqual(body["meta"]["source"], "game-daily")

    def test_bad_query(self):
        r = self.client.get("/api/v1/trends?window=2h")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "INVALID_TREND_QUERY")

    def test_search_down(self):
        def boom():
            raise ConnectionError("down")
        with patch.object(views, "es", boom):
            r = self.client.get("/api/v1/trends")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["error"]["code"], "SEARCH_UNAVAILABLE")

    def test_live_streams(self):
        r = self.client.get("/api/v1/live-streams?app_id=3241660&limit=5")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        a, b = body["data"]
        self.assertEqual((a["name"], a["viewer_count"], a["url"]), ("R.E.P.O.", 8062, "https://chzzk.naver.com/live/c395"))
        self.assertEqual(a["started_at"], "2026-12-19T12:44:16+09:00")
        self.assertIsNone(b["url"])                                         # 채널 값 없음 → null
        self.assertIsNone(b["started_at"])
        self.assertEqual(body["meta"], {"updated_at": "2026-12-19T20:55:00+09:00", "source": "live-streams",
                                        "total": 2, "by_platform": {"twitch": 0, "chzzk": 1, "soop": 1},
                                        "delayed": False})
        self.assertEqual(self.fake.live_kw["query"]["bool"]["must_not"], [{"term": {"adult": True}}])
        self.assertEqual(self.client.get("/api/v1/live-streams?limit=99").json()["error"]["code"], "INVALID_LIVE_QUERY")

    def test_genres(self):
        body = self.client.get("/api/v1/trends/genres").json()
        self.assertEqual(body["data"][0]["genre"], "액션")
        self.assertEqual(body["data"][0]["share"], 1.0)
