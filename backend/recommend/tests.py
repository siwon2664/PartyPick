import json
from unittest.mock import patch

from django.test import SimpleTestCase

from . import steam


def post(client, body):
    return client.post("/api/recommend/party/", json.dumps(body), content_type="application/json")


class PartyTest(SimpleTestCase):
    """스팀·LLM 없이 보유 목록을 직접 넣어 추천 흐름을 확인한다."""

    def test_party(self):
        a = {"owned": [{"app_id": 730, "playtime_forever": 6000}, {"app_id": 570, "playtime_forever": 30}]}
        b = {"owned": [{"app_id": 892970, "playtime_forever": 3000}]}           # Valheim
        r = post(self.client, {"members": [a, b], "filters": {"players": 4, "korean": True}, "reasons": False})
        self.assertEqual(r.status_code, 200)
        games = r.json()["games"]
        self.assertEqual(len(games), 10)
        ids = {g["app_id"] for g in games}
        self.assertFalse(ids & {730, 570, 892970})                              # 가진 게임은 추천 안 함
        self.assertTrue(all(g["korean"] for g in games))
        self.assertTrue(all(g["max_players"] is None or g["max_players"] >= 4 for g in games))

    def test_private_and_hidden(self):
        hidden = {"owned": [{"app_id": 730}, {"app_id": 570}]}                 # 플레이 시간 0 = 숨김
        r = post(self.client, {"members": [{"owned": []}, hidden], "reasons": False, "k": 5})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m["status"] for m in r.json()["members"]], ["private", "playtime_hidden"])
        self.assertEqual(len(r.json()["games"]), 5)

    def test_solo(self):
        me = {"owned": [{"app_id": 730, "playtime_forever": 60000}, {"app_id": 570, "playtime_forever": 30},
                        {"app_id": 892970, "playtime_forever": 0}]}
        d = post(self.client, {"members": [me], "reasons": False}).json()
        pct = [g["top_pct"] for g in d["games"]]
        self.assertEqual(pct, sorted(pct))                                    # 1명이면 점수 순서 그대로
        self.assertTrue(0 < pct[0] <= pct[-1] <= 100)
        self.assertGreaterEqual(d["games"][0]["rank"], 1)
        self.assertEqual({g["app_id"] for g in d["backlog"]}, {570, 892970})  # 많이 한 730은 빠진다
        two = post(self.client, {"members": [me, me], "reasons": False}).json()
        self.assertNotIn("backlog", two)

    def test_bad_request(self):
        self.assertEqual(post(self.client, {"members": []}).status_code, 400)
        self.assertEqual(post(self.client, {"members": [{"owned": []}], "k": 99}).status_code, 400)
        self.assertEqual(self.client.get("/api/recommend/party/").status_code, 405)

    def test_resolve_ids_without_network(self):
        sid = "76561197960287930"
        self.assertEqual(steam.resolve(sid), sid)
        self.assertEqual(steam.resolve(f"https://steamcommunity.com/profiles/{sid}/"), sid)
        with self.assertRaises(steam.SteamError):
            steam.resolve("not a profile!!")


class ParseTest(SimpleTestCase):
    """LLM 응답을 가짜로 바꿔 검증 로직만 확인한다."""

    def ask(self, llm_answer, query="넷이서 할 무료 협동 게임"):
        with patch("reco.llm.chat", return_value=json.dumps(llm_answer)):
            return self.client.post("/api/recommend/parse/", json.dumps({"query": query}),
                                    content_type="application/json")

    def test_clean(self):
        r = self.ask({"players": "4", "korean": True, "max_price": 10000, "free_only": True,
                      "tags": ["협동", "협동", "없는태그"], "exclude_tags": ["공포", "협동"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["filters"], {"players": 4, "korean": True, "max_price": None, "free_only": True,
                                               "tags": ["협동"], "exclude_tags": ["공포"]})

    def test_garbage(self):
        f = self.ask({"players": -3, "korean": "yes", "max_price": "싸게", "tags": "협동"}).json()["filters"]
        self.assertEqual(f, {"players": None, "korean": False, "max_price": None, "free_only": False,
                             "tags": [], "exclude_tags": []})

    def test_bad_query(self):
        self.assertEqual(self.ask({}, query="").status_code, 400)

    def test_party_tag_filter(self):
        a = {"owned": [{"app_id": 892970, "playtime_forever": 3000}]}
        r = post(self.client, {"members": [a], "filters": {"tags": ["협동"], "exclude_tags": ["공포"]},
                               "reasons": False})
        from .views import recommender
        meta = recommender().meta.set_index("app_id")
        ids = [g["app_id"] for g in r.json()["games"]]
        self.assertEqual(len(ids), 10)
        for a in ids:
            self.assertIn("협동", meta.loc[a, "tags_ko"])
            self.assertNotIn("공포", meta.loc[a, "tags_ko"])


class HomeTest(SimpleTestCase):
    """Elasticsearch를 흉내 내 홈 묶음의 거르기와 합치기만 확인한다."""

    def setUp(self):
        from trends import views as T
        self.T = T
        T._cache.clear()
        self.addCleanup(T._cache.clear)

    def test_home(self):
        class FakeES:
            def search(self, index, **kw):
                doc = ({"app_id": 2, "type": "sale_start", "value": 0.5, "price_krw": 550,
                        "detected_at": "2026-12-20T13:10:00Z"} if index == "alerts"
                       else {"app_id": 3, "name": "선택만 있는 게임", "final_picks_7d": 4})
                return {"hits": {"hits": [{"_source": doc}]}}

            def mget(self, index, ids, source):
                return {"docs": [{"_id": "1", "found": True, "_source": {"name": "뜨는 게임", "header_image": "x.jpg"}},
                                 {"_id": "2", "found": True, "_source": {"name": "할인 게임"}}, {"_id": "3", "found": False}]}

        trends = {"data": [{"app_id": 1, "name": None, "trend": {"status": "hot"}},
                           {"app_id": 9, "name": "평소", "trend": {"status": "calm"}}],
                  "meta": {"updated_at": "t", "baseline": "1h", "delayed": False, "window": "1h"}}
        with patch.object(self.T, "es", FakeES), patch.object(self.T, "build_trends", return_value=trends):
            body = self.client.get("/api/v1/home").json()
        d = body["data"]
        self.assertEqual([(g["name"], g["header_image"]) for g in d["trending"]], [("뜨는 게임", "x.jpg")])
        self.assertEqual((d["sales"][0]["name"], d["sales"][0]["detected_at"]), ("할인 게임", "2026-12-20T22:10:00+09:00"))
        self.assertEqual((d["picks"][0]["name"], d["picks"][0]["header_image"]), ("선택만 있는 게임", None))
        self.assertEqual(body["meta"], {"updated_at": "t", "baseline": "1h", "delayed": False})

    def test_search_down(self):
        with patch.object(self.T, "es", side_effect=ConnectionError):
            self.assertEqual(self.client.get("/api/v1/home").status_code, 503)
