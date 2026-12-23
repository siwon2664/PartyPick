import json

from django.contrib.auth import get_user_model
from django.test import Client, TestCase


def post(c, url, body=None):
    token = c.cookies["csrftoken"].value if "csrftoken" in c.cookies else ""
    return c.post(url, json.dumps(body or {}), content_type="application/json", HTTP_X_CSRFTOKEN=token)


class AccountTest(TestCase):
    def setUp(self):
        self.c = Client(enforce_csrf_checks=True)
        self.c.get("/api/v1/account")                       # CSRF 쿠키 받기

    def test_signup_login_logout_and_steam(self):
        self.assertEqual(self.c.get("/api/v1/account").json(), {"user": None})
        r = post(self.c, "/api/v1/account/signup", {"username": "sangbeom", "password": "party-pick-2026"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["user"], {"username": "sangbeom", "steam_profile": ""})
        u = get_user_model().objects.get(username="sangbeom")
        self.assertNotIn("party-pick-2026", u.password)    # 해시로만 저장

        r = post(self.c, "/api/v1/account/steam", {"steam_profile": "https://steamcommunity.com/id/gaben/"})
        self.assertEqual(r.json()["user"]["steam_profile"], "https://steamcommunity.com/id/gaben/")
        post(self.c, "/api/v1/account/logout")
        self.assertEqual(self.c.get("/api/v1/account").json(), {"user": None})

        r = post(self.c, "/api/v1/account/login", {"username": "sangbeom", "password": "party-pick-2026"})
        self.assertEqual(r.json()["user"]["steam_profile"], "https://steamcommunity.com/id/gaben/")

    def test_bad_inputs(self):
        self.assertEqual(post(self.c, "/api/v1/account/signup", {"username": "a!", "password": "party-pick-2026"}).status_code, 400)
        self.assertEqual(post(self.c, "/api/v1/account/signup", {"username": "abc", "password": "1234"}).status_code, 400)
        post(self.c, "/api/v1/account/signup", {"username": "abc", "password": "party-pick-2026"})
        self.assertEqual(post(self.c, "/api/v1/account/signup", {"username": "abc", "password": "party-pick-2026"}).status_code, 409)
        self.assertEqual(post(self.c, "/api/v1/account/steam", {"steam_profile": "https://example.com/x"}).status_code, 400)
        self.assertEqual(post(self.c, "/api/v1/account/steam", {"steam_profile": "76561197960287930"}).status_code, 200)
        self.assertEqual(post(self.c, "/api/v1/account/steam", {"steam_profile": ""}).json()["user"]["steam_profile"], "")

    def test_wrong_password_and_needs_login(self):
        post(self.c, "/api/v1/account/signup", {"username": "abc", "password": "party-pick-2026"})
        post(self.c, "/api/v1/account/logout")
        self.assertEqual(post(self.c, "/api/v1/account/login", {"username": "abc", "password": "wrong-pass-123"}).status_code, 401)
        self.assertEqual(post(self.c, "/api/v1/account/steam", {"steam_profile": "gaben"}).status_code, 401)

    def test_post_without_csrf_token_is_refused(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post("/api/v1/account/login", json.dumps({"username": "a", "password": "b"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)


class PicksTest(TestCase):
    """12/22 시험: 로그인한 채로 고른 게임은 계정에 남고, 취소한 것은 빠진다."""

    def test_recent_picks(self):
        from unittest.mock import patch
        c = Client()
        self.assertEqual(c.get("/api/v1/account/picks").json(), {"data": []})
        c.force_login(get_user_model().objects.create_user("picker", password="x-test-pass-1"))
        run = "0d2c6a0e-3f0a-4a52-9a7e-1c2b3d4e5f60"
        with patch("events.kafka.send", lambda m: False), patch("trends.views.names", lambda ids: {730: "CS2"}):
            for kind, app in (("final_pick", 730), ("final_pick", 570), ("final_pick_cancel", 570)):
                c.post("/api/v1/events", json.dumps({"type": kind, "run_id": run, "app_id": app}),
                       content_type="application/json")
            data = c.get("/api/v1/account/picks").json()["data"]
        self.assertEqual([(d["app_id"], d["name"]) for d in data], [(730, "CS2")])


class FriendsTest(TestCase):
    """12/23 스팀 친구 목록. 스팀 호출은 가짜로 바꾼다 (키·네트워크 없이)."""
    def setUp(self):
        from accounts import views
        views._friends_cache.clear()
        self.c = Client()
        self.c.get("/api/v1/account")
        post(self.c, "/api/v1/account/signup", {"username": "friendtest", "password": "party-pick-2026"})

    def fake(self, private=False):
        import urllib.error
        from unittest import mock
        A, B, C = "76561198000000001", "76561198000000002", "76561198000000003"

        def steam(path, **p):
            if "GetFriendList" in path:
                if private:
                    raise urllib.error.HTTPError("x", 401, "Unauthorized", {}, None)
                return {"friendslist": {"friends": [{"steamid": A}, {"steamid": B}, {"steamid": C}]}}
            return {"response": {"players": [
                {"steamid": A, "personaname": "zed", "personastate": 0, "communityvisibilitystate": 3},
                {"steamid": B, "personaname": "amy", "personastate": 1, "communityvisibilitystate": 1},
                {"steamid": C, "personaname": "bob", "personastate": 1, "gameextrainfo": "Dota 2", "communityvisibilitystate": 3}]}}
        return mock.patch("accounts.views._steam", side_effect=steam)

    def test_profile_from_query_or_account(self):
        self.assertEqual(Client().get("/api/v1/account/friends").json()["meta"]["status"], "no_profile")
        self.assertEqual(self.c.get("/api/v1/account/friends").json()["meta"]["status"], "no_profile")
        self.assertEqual(Client().get("/api/v1/account/friends", {"profile": "a b/c"}).status_code, 400)
        with self.fake():   # 로그인하지 않아도 '나' 칸에 넣은 프로필로 볼 수 있다
            d = Client().get("/api/v1/account/friends", {"profile": "76561198000000009"}).json()
        self.assertEqual(d["meta"]["count"], 3)

    def test_list_sorted_and_private(self):
        post(self.c, "/api/v1/account/steam", {"steam_profile": "76561198000000009"})
        with self.fake():
            d = self.c.get("/api/v1/account/friends").json()
        self.assertEqual(d["meta"], {"status": "ok", "count": 3})
        self.assertEqual([f["name"] for f in d["data"]], ["bob", "amy", "zed"])   # 게임 중 → 온라인 → 오프라인
        self.assertEqual(d["data"][0]["state"], "in_game")
        self.assertFalse(d["data"][1]["public"])
        from accounts import views
        views._friends_cache.clear()
        with self.fake(private=True):
            d = self.c.get("/api/v1/account/friends").json()
        self.assertEqual(d["meta"]["status"], "friends_private")
