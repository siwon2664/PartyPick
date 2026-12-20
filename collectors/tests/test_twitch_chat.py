import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from collectors import twitch_chat as T
from collectors.kafka_shipper import ROUTES, event_ms

M = 1_797_757_200          # 2026-12-20T09:00:00Z


def row(ch, cat, viewers, polled="2026-12-20T09:00:00Z"):
    return {"platform": "twitch", "channel_id": ch, "category_id": cat, "viewer_count": viewers, "polled_at": polled}


class PickTest(unittest.TestCase):
    def test_steam_games_by_viewers_with_cap(self):
        rows = [row(f"a{i}", "1", 1000 - i) for i in range(7)] + [row("b", "2", 10), row("c", "999", 5000),
                                                                   row("", "2", 9000)]
        got = T.pick_channels(rows, {"1", "2"}, limit=10, per_game=5)
        self.assertEqual(list(got), ["a0", "a1", "a2", "a3", "a4", "b"])     # 게임마다 5개, 스팀 게임 아닌 999 뺌
        self.assertEqual(len(T.pick_channels(rows, {"1", "2"}, limit=3)), 3)

    def test_latest_round_only(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "stream_viewers" / "twitch" / "dt=2026-12-20" / "hour=18.jsonl"
            f.parent.mkdir(parents=True)
            lines = [row("old", "1", 5, "2026-12-20T08:55:00Z"), row("new", "1", 5)]
            f.write_text("".join(json.dumps(x) + "\n" for x in lines) + "깨진 줄\n", "utf-8")
            self.assertEqual([r["channel_id"] for r in T.latest_twitch_rows(Path(d))], ["new"])


class ParseTest(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(T.parse(":ab!ab@ab.tmi.twitch.tv PRIVMSG #Chan :안녕 #x"), ("PRIVMSG", "chan", "ab"))
        self.assertEqual(T.parse("@badge=1;color= :ab!ab@ab PRIVMSG #c :hi"), ("PRIVMSG", "c", "ab"))
        self.assertEqual(T.parse("PING :tmi.twitch.tv"), ("PING", None, None))
        self.assertEqual(T.parse(":justinfan1!justinfan1@x JOIN #c"), ("JOIN", "c", "justinfan1"))


class CountsTest(unittest.TestCase):
    def test_only_channels_joined_for_whole_minute(self):
        c = T.Counts()
        c.connected(M - 30)
        c.join("a", M - 10)
        c.join("b", M + 5)                       # 중간에 들어옴 → 이 1분은 모름
        for t in (M + 1, M + 2, M + 59):
            c.message("a", t)
        c.message("b", M + 6)
        c.message("x", M + 6)                    # 들어가지 않은 채널
        c.message("a", M + 61)                   # 다음 1분
        rows = c.flush(M, {"a": "1", "b": "1"})
        self.assertEqual(rows, [{"channel": "a", "game_id": "1", "minute": "2026-12-20T09:00:00Z", "message_count": 3}])
        rows = c.flush(M + 60, {"a": "1", "b": "1"})
        self.assertEqual([(r["channel"], r["message_count"]) for r in rows], [("a", 1), ("b", 0)])   # 조용하면 0

    def test_reconnect_mid_minute_drops_that_minute(self):
        c = T.Counts()
        c.connected(M - 60)
        c.join("a", M - 60)
        c.message("a", M + 1)
        c.disconnected()
        c.connected(M + 20)
        c.join("a", M + 21)
        self.assertEqual(c.flush(M, {"a": "1"}), [])
        self.assertEqual(c.counts, {})

    def test_left_channel_not_reported(self):
        c = T.Counts()
        c.connected(M - 60)
        c.join("a", M - 60)
        self.assertEqual(c.flush(M, {}), [])     # 다시 고를 때 빠진 채널


class FakeIrc:
    nick = "justinfan1"

    def __init__(self):
        self.sent = []

    def send(self, text):
        self.sent.append(text)


class CollectorTest(unittest.TestCase):
    def test_refresh_joins_and_parts(self):
        col = T.Collector(irc=FakeIrc())
        col.channels = {"old": "1", "keep": "1"}
        with mock.patch.object(T, "latest_twitch_rows", return_value=[row("keep", "1", 9), row("new", "2", 5)]), \
                mock.patch.object(T, "steam_categories", return_value={"1", "2"}):
            col.refresh()
        self.assertEqual(col.channels, {"keep": "1", "new": "2"})
        self.assertEqual(col.irc.sent, ["PART #old"])
        self.assertEqual(col.to_join, ["new"])

    def test_ping_join_and_messages(self):
        col = T.Collector(irc=FakeIrc())
        col.counts.connected(M - 60)
        col.on_line("PING :tmi.twitch.tv", M - 50)
        col.on_line(":justinfan1!justinfan1@x JOIN #a", M - 50)
        col.on_line(":u!u@u PRIVMSG #a :hi", M + 3)
        self.assertEqual(col.irc.sent, ["PONG :tmi.twitch.tv"])
        self.assertEqual(col.counts.flush(M, {"a": "1"})[0]["message_count"], 1)
        with self.assertRaises(ConnectionError):
            col.on_line(":tmi.twitch.tv RECONNECT", M + 70)


class ShipTest(unittest.TestCase):
    def test_route_and_time(self):
        route = {folder: (topic, key) for folder, topic, key in ROUTES}["chat_counts"]
        msg = {"channel": "a", "game_id": "1", "minute": "2026-12-20T09:00:00Z", "message_count": 3}
        self.assertEqual((route[0], route[1](msg)), ("chat-counts", "1"))
        self.assertEqual(event_ms(msg), M * 1000)


if __name__ == "__main__":
    unittest.main()
