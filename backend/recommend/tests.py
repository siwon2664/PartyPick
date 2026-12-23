import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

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

    def test_coop_and_players(self):
        """협동 4인: 대전이 주된 게임은 빠지고, 인원을 모르는 게임은 뒤로 간다"""
        from .views import recommender
        rec = recommender()
        ok = dict(zip(rec.cand_ids, rec.allowed(tags=["협동"])))
        self.assertEqual([a for a in (730, 570, 440, 359550, 714010, 578080, 1172470, 252950) if ok[a]], [])
        self.assertEqual([a for a in (550, 218620, 1966720, 105600, 553850, 620) if not ok[a]], [])
        self.assertTrue(dict(zip(rec.cand_ids, rec.allowed(tags=["협동", "PvP"])))[570])      # 대전도 원하면 그대로
        four = dict(zip(rec.cand_ids, rec.allowed(tags=["협동"], players=4)))
        self.assertEqual((four[620], four[2246340], four[1966720]), (False, True, True))
        me = {"owned": [{"app_id": 892970, "playtime_forever": 3000}]}
        games = lambda f: post(self.client, {"members": [me], "filters": f, "reasons": False, "k": 20}).json()["games"]
        self.assertTrue(all(g["max_players"] for g in games({"players": 4, "tags": ["협동"]})))
        narrow = [g["max_players"] is None for g in games({"players": 4, "tags": ["협동", "축구"]})]
        self.assertTrue(any(narrow) and narrow == sorted(narrow))

    def test_taste_and_skip(self):
        g = lambda *ids: {"owned": [{"app_id": a, "playtime_forever": 3000} for a in ids]}
        ask = lambda **kw: post(self.client, {"members": [g(105600, 413150), g(105600, 892970), {"owned": []}], "reasons": False, **kw})
        d = ask().json()
        self.assertEqual((d["taste"]["together_count"], d["taste"]["together"][0]["app_id"]), (1, 105600))
        self.assertIn("크래프팅", d["taste"]["tags"])
        gone = [x["app_id"] for x in d["games"][:3]]
        self.assertFalse(set(gone) & {x["app_id"] for x in ask(exclude_apps=gone).json()["games"]})
        self.assertEqual(ask(exclude_apps=["x"]).status_code, 400)

    def test_similar_and_tags(self):
        ids = [x["app_id"] for x in self.client.get("/api/recommend/similar/892970/").json()["games"]]
        self.assertEqual((len(ids), 892970 in ids), (6, False))
        self.assertEqual(self.client.get("/api/recommend/similar/1/").json(), {"games": []})
        self.assertIn("협동", self.client.get("/api/recommend/tags/").json()["tags"])

    def test_blockers(self):
        d = post(self.client, {"members": [{"owned": []}], "filters": {"tags": ["협동", "없는태그"]}}).json()
        self.assertEqual((d["games"], [b["condition"] for b in d["blockers"]]), ([], ["태그 '없는태그' (스팀에 없는 태그)"]))
        self.assertGreater(d["blockers"][0]["count"], 100)

    def test_reasons_later(self):
        ask = lambda i: self.client.post("/api/recommend/reasons/", json.dumps({"id": i}), content_type="application/json")
        with patch("recommend.views.reranker") as r:
            r.return_value.rerank.side_effect = lambda inputs, ids, **kw: [(a, "이유") for a in ids]
            d = post(self.client, {"members": [{"owned": [{"app_id": 730, "playtime_forever": 600}]}], "reasons": "later"}).json()
            r.assert_not_called()
            self.assertEqual(ask(d["reasons_id"]).json()["reasons"], {str(g["app_id"]): "이유" for g in d["games"]})
            self.assertEqual([ask(d["reasons_id"]).status_code, ask(3).status_code], [404, 400])      # 한 번만

    def test_svd_weight_grows_with_games(self):
        """해 본 게임이 적으면 SVD를 약하게, 많으면 최대값까지 (reco/methods.py DELTA_PER)"""
        from reco.methods import DELTA, Recommender
        rec = Recommender.__new__(Recommender)
        rec.pop = np.zeros(1)
        parts = (np.zeros(1), None, None, np.ones(1))
        score = lambda n: rec.user_score([], np.ones(n), 0, parts=parts)[0]
        self.assertEqual([score(0), score(5), score(1000)], [0, 1, DELTA])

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

    def test_ignored(self):
        r = self.ask({"tags": ["축구"], "ignored": ["두 시간 안에 끝나는", 3, " "]}).json()
        self.assertEqual((r["filters"]["tags"], r["ignored"]), (["축구"], ["두 시간 안에 끝나는"]))
        self.assertEqual(self.ask({"ignored": "x"}).json()["ignored"], [])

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
                           {"app_id": 3, "name": "동접만 오른 게임", "trend": {"status": "players"}},
                           {"app_id": 9, "name": "평소", "trend": {"status": "calm"}}],
                  "meta": {"updated_at": "t", "baseline": "1h", "delayed": False, "window": "1h"}}
        with patch.object(self.T, "es", FakeES), patch.object(self.T, "build_trends", return_value=trends):
            body = self.client.get("/api/v1/home").json()
        d = body["data"]
        self.assertEqual([g["app_id"] for g in d["trending"]], [1, 3])   # 동접 급상승도 뜨는 게임, 평소(calm)는 뺀다
        self.assertEqual((d["trending"][0]["name"], d["trending"][0]["header_image"]), ("뜨는 게임", "x.jpg"))
        self.assertEqual((d["sales"][0]["name"], d["sales"][0]["detected_at"]), ("할인 게임", "2026-12-20T22:10:00+09:00"))
        self.assertEqual((d["picks"][0]["name"], d["picks"][0]["header_image"]), ("선택만 있는 게임", None))
        self.assertEqual(body["meta"], {"updated_at": "t", "baseline": "1h", "delayed": False})

    def test_search_down(self):
        with patch.object(self.T, "es", side_effect=ConnectionError):
            self.assertEqual(self.client.get("/api/v1/home").status_code, 503)


class LimitTest(TestCase):      # 세션을 DB에도 쓴다
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @patch("recommend.steam.owned_games", return_value=[(730, 600)])
    @patch("recommend.steam.resolve", side_effect=lambda m: m)
    def test_profiles(self, resolve, owned):
        body = {"members": ["76561198000000000"] * 8, "reasons": False}
        self.assertEqual([post(self.client, body).status_code for _ in range(7)], [200] * 6 + [429])   # 48명까지
        self.assertEqual(owned.call_count, 48)                           # 막힌 요청은 스팀을 부르지 않는다
        with patch("recommend.limits.PROFILES_TOTAL", 50):               # 쿠키를 지워도 전체 한도에 걸린다
            self.assertEqual(post(self.client_class(), body).status_code, 429)
        self.assertEqual(post(self.client_class(), body).status_code, 200)

    @patch("recommend.steam.summary", return_value={"nickname": "시원<b>", "avatar": None})
    @patch("recommend.steam.resolve", side_effect=lambda t: "1" if t == "ok" else (_ for _ in ()).throw(steam.SteamError("스팀 프로필을 찾지 못했어요")))
    def test_nickname(self, resolve, nickname):
        ask = lambda b: self.client.post("/api/recommend/profile/", json.dumps(b), content_type="application/json")
        self.assertEqual([ask({"profile": " ok "}).json(), ask({"profile": "ok"}).json()], [{"nickname": "시원<b>", "avatar": None}] * 2)
        self.assertEqual(nickname.call_count, 1)                         # 두 번째는 캐시
        self.assertEqual([ask({"profile": "no"}).status_code, ask({"profile": ""}).status_code, ask({"profile": 3}).status_code], [404, 400, 400])
        with patch("recommend.limits.PROFILES_TOTAL", 0):
            self.assertEqual(ask({"profile": "new"}).status_code, 429)

    @patch("recommend.limits.LLM_TOTAL", 1)
    @patch("recommend.views.parse_query", return_value={})
    def test_llm(self, parse_query):
        ask = lambda: self.client.post("/api/recommend/parse/", '{"query": "협동"}', content_type="application/json")
        self.assertEqual([ask().status_code, ask().status_code], [200, 429])
        with patch("recommend.views.reranker") as r:                     # 추천은 이유 없이 계속 된다
            d = post(self.client, {"members": [{"owned": [{"app_id": 730, "playtime_forever": 600}]}]})
        self.assertEqual(d.status_code, 200)
        r.assert_not_called()

    def test_login(self):
        get_user_model().objects.create_user("owner", password="party-pick-2026")
        go = lambda pw, ip="1.1.1.1": self.client.post("/api/v1/account/login", json.dumps({"username": "owner", "password": pw}),
                                                       content_type="application/json", REMOTE_ADDR=ip).status_code
        self.assertEqual([go("x") for _ in range(9)] + [go("party-pick-2026")], [401] * 9 + [200])       # 맞으면 다시 센다
        self.assertEqual([go("x") for _ in range(11)], [401] * 10 + [429])
        self.assertEqual(go("party-pick-2026"), 429)                     # 막힌 동안은 맞아도 안 된다
        self.assertEqual(go("party-pick-2026", "2.2.2.2"), 200)          # 다른 곳에 있는 주인은 들어온다

    @patch("events.kafka.send", return_value=True)
    def test_signup_and_events(self, send):
        up = lambda n: self.client_class().post("/api/v1/account/signup", json.dumps({"username": n, "password": "party-pick-2026"}),
                                                content_type="application/json").status_code
        with patch("recommend.limits.SIGNUPS_PER_IP", 1):
            self.assertEqual([up("one"), up("a!"), up("two")], [201, 400, 429])
        pick = lambda c, app=730: c.post("/api/v1/events", json.dumps({"type": "final_pick", "run_id": "0" * 8 + "-0000-0000-0000-" + "0" * 12, "app_id": app}),
                                         content_type="application/json").status_code
        with patch("recommend.limits.EVENTS_PER_SESSION", 2), patch("recommend.limits.EVENTS_PER_IP", 3):
            self.assertEqual([pick(self.client) for _ in range(3)], [201, 201, 429])
            self.assertEqual([pick(self.client_class()) for _ in range(2)], [201, 429])      # 쿠키를 지워도 걸린다
        self.assertEqual(send.call_count, 3)

    def test_friends(self):
        with patch("accounts.views.build_friends", return_value={"data": [], "meta": {}}) as build, \
             patch("recommend.limits.FRIENDS_PER_IP", 1), patch.dict("accounts.views._friends_cache", clear=True):
            ask = lambda p: self.client.get("/api/v1/account/friends", {"profile": p}).status_code
            self.assertEqual([ask("aaa"), ask("aaa"), ask("bbb")], [200, 200, 429])          # 캐시에 있으면 세지 않는다
        self.assertEqual(build.call_count, 1)

    def test_odd_input_is_400(self):
        raw = lambda u, b: self.client.post(u, b, content_type="application/json").status_code
        deep = "[" * 200_000
        for u in ("/api/recommend/party/", "/api/recommend/parse/", "/api/v1/account/login", "/api/v1/events"):
            self.assertEqual(raw(u, deep), 400, u)
        for b in ('{"members": [{"owned": [{"app_id": 1%s}]}]}' % ("0" * 30), '{"members": [{"owned": []}], "k": Infinity}',
                  '{"members": [{"owned": []}], "filters": [1]}'):
            self.assertEqual(raw("/api/recommend/party/", b), 400, b[:60])


class SavedPartyTest(TestCase):
    URL = "/api/v1/saved-parties"
    PARTY = {"name": " 금요일 ", "members": [{"profile": "https://steamcommunity.com/id/a", "nickname": "에이"}, {"profile": "b", "nickname": None}],
             "filters": {"tags": "협동"}, "result": {"members": [], "games": [{"app_id": 730, "reason": "이유"}]}, "at": "2026-12-22T10:00:00Z"}

    def save(self, client, **change):
        return client.post(self.URL, json.dumps({**self.PARTY, **change}), content_type="application/json")

    def test_only_mine(self):
        self.assertEqual((self.client.get(self.URL).status_code, self.save(self.client).status_code,
                          self.client.delete(self.URL + "/1").status_code), (401, 401, 401))
        a, b = self.client_class(), self.client_class()
        for c, n in ((a, "a1"), (b, "b1")):
            c.force_login(get_user_model().objects.create_user(n))
        r = self.save(a)
        self.assertEqual(r.status_code, 201)
        self.save(a, name="둘째")
        got = a.get(self.URL).json()["data"]
        self.assertEqual([p["name"] for p in got], ["둘째", "금요일"])
        self.assertEqual({k: got[1][k] for k in ("members", "filters", "result", "at")}, {k: self.PARTY[k] for k in ("members", "filters", "result", "at")})
        one = f"{self.URL}/{got[1]['id']}"
        self.assertEqual(b.get(self.URL).json()["data"], [])                 # 남의 파티는 안 보이고 못 지운다
        rename = lambda c, n: c.patch(one, json.dumps({"name": n}), content_type="application/json")
        self.assertEqual([rename(b, "남의 것").status_code, rename(a, "").status_code, rename(a, 3).status_code], [404, 400, 400])
        self.assertEqual(rename(a, " 토요일 ").json()["data"], {**got[1], "name": "토요일"})
        self.assertEqual((b.delete(one).status_code, a.delete(one).status_code, a.delete(one).status_code), (404, 200, 404))

    def test_invite(self):
        """파티원에게도 보이기: 등록한 스팀 프로필이 파티원과 같은 계정에만 보인다"""
        from accounts.models import Profile
        A, B, C = "76561198000000001", "76561198000000002", "76561198000000003"
        users = {}
        for n, sid in (("a1", A), ("b1", "https://steamcommunity.com/id/b"), ("c1", C), ("d1", "")):
            u = get_user_model().objects.create_user(n)
            Profile.objects.create(user=u, steam_profile=sid)
            users[n] = self.client_class()
            users[n].force_login(u)
        a, b = users["a1"], users["b1"]
        invited = lambda c: [p["name"] for p in c.get(self.URL).json()["invited"]]
        patch_ = lambda c, body: c.patch(one, json.dumps(body), content_type="application/json")
        party = {"result": {"members": [{"steam_id": A}, {"steam_id": B}, {"steam_id": None}], "games": []}}
        with patch("recommend.steam.resolve", side_effect=lambda t: B if t.endswith("/b") else t):
            one = f"{self.URL}/{self.save(a, **party).json()['data']['id']}"
            self.assertEqual([invited(c) for c in users.values()], [[], [], [], []])                  # 기본은 안 보인다
            self.assertTrue(patch_(a, {"shared": True}).json()["data"]["shared"])
            self.assertEqual([invited(c) for c in users.values()], [[], ["금요일"], [], []])          # 파티원만. 만든 사람은 내 파티에
            self.assertTrue(patch_(a, {"name": "토요일"}).json()["data"]["shared"])                   # 이름만 바꾸면 그대로 보인다
            off = patch_(a, {"shared": False}).json()["data"]["shared"]
            self.assertEqual((off, invited(b), b.delete(one).status_code), (False, [], 404))         # 끄면 다시 안 보인다
            patch_(a, {"shared": True})
            self.assertEqual((patch_(b, {"name": "x"}).status_code, users["c1"].delete(one).status_code), (404, 404))
            self.assertEqual(patch_(a, {"shared": "yes"}).status_code, 400)
            self.assertEqual(b.delete(one).status_code, 200)                                         # 받은 사람은 숨기기만
            self.assertEqual((invited(b), len(a.get(self.URL).json()["data"])), ([], 1))
            self.assertTrue(self.save(a, name="둘째", shared=True, **party).json()["data"]["shared"])
            self.assertEqual(invited(b), ["둘째"])
        with patch("recommend.steam.resolve", side_effect=steam.SteamError("연결")):                  # 스팀이 안 돼도 내 파티는 나온다
            cache.clear()
            self.assertEqual((b.get(self.URL).status_code, invited(b)), (200, []))

    def test_limits(self):
        self.client.force_login(get_user_model().objects.create_user("a1"))
        for bad in ({"name": ""}, {"name": "가" * 41}, {"members": []}, {"members": [{"profile": "a"}] * 9}, {"members": ["a"]},
                    {"filters": None}, {"result": {}}, {"result": {"members": [], "games": ["x" * 100_000]}}):
            self.assertEqual(self.save(self.client, **bad).status_code, 400, str(bad)[:60])
        self.assertEqual(self.client.post(self.URL, "[]", content_type="application/json").status_code, 400)
        self.assertEqual([self.save(self.client).status_code for _ in range(21)], [201] * 20 + [409])

    def test_csrf(self):
        c = self.client_class(enforce_csrf_checks=True)
        c.force_login(get_user_model().objects.create_user("a1"))
        self.assertEqual((self.save(c).status_code, c.delete(self.URL + "/1").status_code, c.patch(self.URL + "/1").status_code), (403, 403, 403))


class VoteTest(TestCase):
    URL = "/api/v1/votes"
    IDS = [548430, 892970, 1966720]

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def send(self, path="", **body):
        return self.client.post(self.URL + path, json.dumps(body), content_type="application/json")

    def test_vote(self):
        made = self.send(title=" 금요일 ", app_ids=self.IDS).json()["data"]
        t = "/" + made["token"]
        vote = lambda who, **c: self.send(t + "/ballot", voter=who, name=who.upper(), choices=c)
        self.assertEqual(vote("a", **{"548430": "like"}).status_code, 200)
        vote("b", **{"548430": "nope", "892970": "like"})
        vote("a", **{"892970": "like"})                                          # 다시 보내면 바뀐다
        r = self.client.get(self.URL + t)
        d = r.json()["data"]
        self.assertEqual((d["title"], [g["app_id"] for g in d["games"]], d["picked"]), ("금요일", self.IDS, None))
        self.assertEqual(d["ballots"], [{"name": "A", "choices": {"892970": "like"}}, {"name": "B", "choices": {"548430": "nope", "892970": "like"}}])
        self.assertNotIn(made["owner"], r.content.decode())
        for bad in ({"1": "like"}, {"548430": "played"}, {"548430": []}):
            self.assertEqual(vote("c", **bad).status_code, 400)
        self.assertEqual(self.send(t + "/ballot", voter="c", name=" ", choices={}).status_code, 400)
        pick = lambda owner, a: self.send(t + "/pick", owner=owner, app_id=a).status_code
        self.assertEqual([pick("x", 548430), pick(made["owner"], 1), pick(made["owner"], 548430)], [403, 400, 200])
        self.assertEqual(vote("a", **{"548430": "like"}).status_code, 409)       # 정해지면 닫힌다
        self.assertEqual((pick(made["owner"], None), vote("a", **{"548430": "like"}).status_code), (200, 200))
        with patch("recommend.votes.MAX_VOTERS", 2):
            self.assertEqual((vote("c").status_code, vote("b").status_code), (409, 200))

    def test_members_see_it(self):
        from accounts.models import Profile
        A, B, C = "76561198000000001", "76561198000000002", "76561198000000003"
        c = {}
        for n, sid in (("a1", A), ("b1", B), ("c1", C)):
            u = get_user_model().objects.create_user(n)
            Profile.objects.create(user=u, steam_profile=sid)
            c[n] = self.client_class()
            c[n].force_login(u)
        make = lambda who, title: who.post(self.URL, json.dumps({"title": title, "app_ids": self.IDS, "members": [A, B, None, "x"]}), content_type="application/json")
        seen = lambda who: [(v["title"], v["mine"], "owner" in v) for v in who.get(self.URL).json()["data"]]
        self.assertEqual(make(c["a1"], "금요일").status_code, 201)
        self.assertEqual([seen(x) for x in (c["a1"], c["b1"], c["c1"], self.client)], [[("금요일", True, True)], [("금요일", False, False)], [], []])
        make(self.client, "비회원")                                               # 로그인하지 않으면 남의 화면에 띄우지 못한다
        self.assertEqual(len(seen(c["b1"])), 1)
        self.assertNotIn(A, c["b1"].get(self.URL).content.decode())
        strict = self.client_class(enforce_csrf_checks=True)
        self.assertEqual(make(strict, "x").status_code, 403)

    def test_limits_and_expiry(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Vote
        for bad in ({"title": ""}, {"app_ids": []}, {"app_ids": [1]}, {"app_ids": ["548430"]}, {"app_ids": self.IDS * 2}):
            self.assertEqual(self.send(**{"title": "a", "app_ids": self.IDS, **bad}).status_code, 400, str(bad))
        t = self.send(title="a", app_ids=self.IDS).json()["data"]["token"]
        Vote.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual([self.client.get(f"{self.URL}/{x}").status_code for x in (t, "no")], [404, 404])
        self.send(title="b", app_ids=self.IDS)
        self.assertEqual(Vote.objects.count(), 1)                                # 지난 투표는 새로 만들 때 지운다
        with patch("recommend.votes.VOTES_A_DAY", 1):
            self.assertEqual(self.send(title="a", app_ids=self.IDS).status_code, 429)


class SpaTest(SimpleTestCase):
    def test_spa(self):
        with tempfile.TemporaryDirectory() as d:
            dist = Path(d, "dist")
            (dist / "assets").mkdir(parents=True)
            (dist / "index.html").write_text("vue")
            (dist / "assets/a.js").write_text("js")
            Path(d, "secret.txt").write_text("secret")
            with self.settings(DIST=dist):
                get = lambda u: self.client.get(u)
                body = lambda r: b"".join(r.streaming_content)
                for u in ("/", "/party", "/trends?game=1"):
                    self.assertEqual(body(get(u)), b"vue")
                self.assertEqual(body(get("/assets/a.js")), b"js")
                r = get("/")
                r.close()          # 열어 둔 파일이 있으면 윈도우에서 폴더를 못 지운다
                h = r.headers
                self.assertIn("default-src 'self'", h["Content-Security-Policy"])
                self.assertNotIn("unsafe", h["Content-Security-Policy"])
                self.assertIn("camera=()", h["Permissions-Policy"])
                self.assertIn("max-age=", h["Strict-Transport-Security"])
                self.assertEqual(get("/assets/no.js").status_code, 404)
                self.assertEqual(get("/api/no").status_code, 404)
                for u in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt"):
                    r = get(u)
                    self.assertNotIn(b"secret", body(r) if r.streaming else r.content)


class ArtTest(SimpleTestCase):
    def test_art(self):
        cache.clear()
        self.addCleanup(cache.clear)
        get = lambda a, k="hero": self.client.get(f"/api/v1/games/{a}/art/{k}")
        steam_says = lambda a: json.dumps({"response": {"store_items": [{"assets": a}]}}).encode()
        with patch("recommend.game.urllib.request.urlopen") as u:
            u.return_value.__enter__.return_value.read.return_value = steam_says(
                {"asset_url_format": "steam/apps/7/${FILENAME}?t=1", "library_hero": "ab/library_hero.jpg", "header": "cd/header_koreana.jpg"})
            r = get(7)
            self.assertEqual((r.status_code, r["Location"]),
                             (302, "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/7/ab/library_hero.jpg?t=1"))
            self.assertIn("/apps/7/cd/header_koreana.jpg", get(7, "header")["Location"])
            self.assertEqual([get(7, "poster").status_code, get(7, "no").status_code, get(10**30).status_code], [404] * 3)
            self.assertEqual(u.call_count, 1)                            # 하루 동안 다시 묻지 않는다
            u.side_effect = TimeoutError
            self.assertEqual(get(8).status_code, 404)


class GameTest(SimpleTestCase):
    """게임 상세: 없는 게임은 404, 검색 서버가 죽으면 503."""

    def setUp(self):
        from trends import views as T
        self.T = T
        T._cache.clear()
        self.addCleanup(T._cache.clear)

    def test_not_found(self):
        class FakeES:
            def options(self, **kw):
                return self

            def get(self, **kw):
                return {"found": False}

        with patch.object(self.T, "es", FakeES):
            r = self.client.get("/api/v1/games/1")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (404, "GAME_NOT_FOUND"))

    def test_search_down(self):
        with patch.object(self.T, "es", side_effect=ConnectionError):
            self.assertEqual(self.client.get("/api/v1/games/1").status_code, 503)
