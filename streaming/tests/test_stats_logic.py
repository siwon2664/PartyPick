"""game-stats 계산 규칙 시험 (Flink 없이).

    python -X utf8 -m unittest discover -s streaming/tests -t streaming
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stats_logic as L  # noqa: E402
import game_stats_loader as GL  # noqa: E402

T0 = L.parse_ts("2026-12-19T09:00:00Z")
STARTED = L.parse_ts("2026-12-19T08:37:00Z")
CMAP = {("soop", "00040297"): 3241660, ("soop", "00040162"): 1966720}


def msg(sid, cid="00040297", viewers=100):
    return {"platform": "soop", "stream_id": sid, "category_id": cid, "viewer_count": viewers}


class SnapshotTest(unittest.TestCase):
    def test_dedupe_and_sum(self):
        s = L.Snapshot(T0)
        self.assertTrue(s.add(msg("a", viewers=100)))
        self.assertFalse(s.add(msg("a", viewers=100)))      # Kafka 중복
        s.add(msg("b", viewers=50))
        s.add(msg("c", cid="00040162", viewers=7))
        s.add(msg("d", cid="99999999", viewers=1000))        # 매핑 없음 → 뺌
        s.add(msg("e", viewers=None))                        # 모르는 값 → 0으로 세지 않음
        self.assertEqual(s.per_app("soop", CMAP), {3241660: 150, 1966720: 7})

    def test_zero_for_missing_known_games(self):
        known = {}
        ev = L.snapshot_events("soop", T0, {3241660: 150, 1966720: 7}, known)
        self.assertEqual(len(ev), 2)
        ev = L.snapshot_events("soop", T0 + 300, {3241660: 120}, known)
        self.assertIn((1966720, "soop", T0 + 300, 0), ev)
        ev = L.snapshot_events("soop", T0 + 300 + L.KNOWN_FOR + 1, {}, known)
        self.assertEqual(ev, [])                             # 3일 넘게 안 보이면 잊음
        self.assertEqual(known, {})


class GameStateTest(unittest.TestCase):
    def test_duplicate_and_late_samples(self):
        st = L.new_state()
        self.assertTrue(L.add_sample(st, "players", T0, 100))
        self.assertFalse(L.add_sample(st, "players", T0, 100))   # 같은 시각 다시
        self.assertTrue(L.add_sample(st, "players", T0 - 300, 80))  # 늦게 온 옛 값
        self.assertEqual(st["now"]["players"], (T0, 100))
        self.assertFalse(L.add_sample(st, "players", T0 + 300, None))

    def test_1h_baseline_and_hot(self):
        st = L.new_state()
        for i in range(12):                                  # 1시간 동안 평소 100명, 동접 1000명
            t = T0 + i * 300
            L.add_sample(st, "soop", t, 100)
            L.add_sample(st, "players", t, 1000)
        now = T0 + 12 * 300
        L.add_sample(st, "soop", now, 200)
        L.add_sample(st, "players", now, 1300)
        doc = L.make_doc(3241660, st, STARTED)
        self.assertEqual(doc["baseline"], "1h")
        self.assertEqual(doc["viewer_ratios"]["soop"], 2.0)   # 지금 값은 평소에서 뺌
        self.assertEqual(doc["viewer_ratio"], 2.0)
        self.assertEqual(doc["player_ratio"], 1.3)
        self.assertEqual(doc["status"], "hot")
        self.assertEqual(doc["viewers"], {"twitch": None, "chzzk": None, "soop": 200})
        self.assertEqual(doc["viewers_now"], 200)
        self.assertEqual(doc["updated_at"], L.iso(now))

    def test_3d_baseline_after_three_days(self):
        st = L.new_state()
        start = STARTED
        for i in range(0, 3 * 24 * 12 + 1):                  # 3일 동안 5분마다 50명
            L.add_sample(st, "twitch", start + i * 300, 50)
        now = start + 3 * L.DAY + 300
        L.add_sample(st, "twitch", now, 100)
        doc = L.make_doc(1, st, STARTED)
        self.assertEqual(doc["baseline"], "3d")
        self.assertAlmostEqual(doc["viewer_ratios"]["twitch"], 2.0, places=2)
        self.assertEqual(doc["status"], "stream")             # 동접 모름 → hot 아님
        self.assertIsNone(doc["player_ratio"])
        self.assertLessEqual(len(st["hours"]["twitch"]), 3 * 24 + 2)  # 오래된 시간은 버림

    def test_small_platform_not_in_average(self):
        st = L.new_state()
        for i in range(6):
            L.add_sample(st, "chzzk", T0 + i * 300, 2)       # 평소 2명 → 배율은 있지만 평균에서 뺌
            L.add_sample(st, "twitch", T0 + i * 300, 1000)
        L.add_sample(st, "chzzk", T0 + 1800, 20)
        L.add_sample(st, "twitch", T0 + 1800, 1100)
        doc = L.make_doc(1, st, STARTED)
        self.assertEqual(doc["viewer_ratios"]["chzzk"], 10.0)
        self.assertEqual(doc["viewer_ratio"], 1.1)
        self.assertEqual(doc["status"], "calm")

    def test_unknown_stays_null(self):
        st = L.new_state()
        L.add_sample(st, "players", T0, 0)
        doc = L.make_doc(1, st, STARTED)
        self.assertEqual(doc["players_now"], 0)               # 0은 0
        self.assertIsNone(doc["player_ratio"])                # 평소 없음 → null
        self.assertIsNone(doc["viewers_now"])
        self.assertIsNone(doc["viewer_ratio"])
        self.assertEqual(doc["status"], "calm")
        for k in ("chat_per_min", "recent_positive_ratio", "final_picks_7d"):
            self.assertIn(k, doc)                              # 계약 ①: 필드를 빼지 않고 null
            self.assertIsNone(doc[k])

    def test_status(self):
        self.assertEqual(L.status_of(1.5, 1.2), "hot")
        self.assertEqual(L.status_of(1.5, 1.19), "stream")
        self.assertEqual(L.status_of(1.49, 3), "calm")
        self.assertEqual(L.status_of(None, None), "calm")


class LoaderTest(unittest.TestCase):
    def test_actions(self):
        doc = {"app_id": 3241660, "viewers": {"soop": 1}, "status": "calm", "updated_at": "2026-12-19T15:05:00Z"}
        up, ts = GL.actions_for({**doc, "chat_per_min": None, "final_picks_7d": 3})
        self.assertNotIn("chat_per_min", up["doc"])                  # null은 색인 값을 덮지 않음
        self.assertEqual(up["doc"]["final_picks_7d"], 3)
        self.assertEqual((up["_op_type"], up["_index"], up["_id"], up["doc_as_upsert"]),
                         ("update", "game-stats", "3241660", True))
        self.assertEqual(ts["_index"], "game-stats-ts-2026.12.20")   # 한국 날짜
        self.assertEqual(ts["_id"], "3241660-202612191505")
        self.assertEqual(ts["_source"]["ts"], "2026-12-19T15:05:00Z")

    def test_latest_only(self):
        a = {"app_id": 1, "updated_at": "2026-12-19T15:05:00Z", "v": 1}
        b = {"app_id": 1, "updated_at": "2026-12-19T15:05:30Z", "v": 2}
        c = {"app_id": 1, "updated_at": "2026-12-19T15:10:00Z", "v": 3}
        self.assertEqual([d["v"] for d in GL.latest_only([a, b, c])], [2, 3])


if __name__ == "__main__":
    unittest.main()
