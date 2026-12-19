"""지금 방송 목록과 급상승 알림 시험 (Flink·Elasticsearch 없이)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_stats_loader as GL  # noqa: E402
import stats_logic as L  # noqa: E402

CMAP = {("soop", "00040297"): 3241660}


def row(sid, at="2026-12-19T13:00:00Z", cid="00040297", viewers=30):
    return {"platform": "soop", "stream_id": sid, "category_id": cid, "category_name": "R.E.P.O.", "title": "레포 같이",
            "viewer_count": viewers, "language": None, "started_at": "2026-12-19T12:00:00Z", "polled_at": at}


class LiveTest(unittest.TestCase):
    def test_live_doc(self):
        d = L.live_doc(row("a"), CMAP)
        self.assertEqual(d["app_id"], 3241660)
        self.assertEqual(set(d), set(L.LIVE_FIELDS) | {"app_id"})
        self.assertIsNone(d["language"])                             # 모르는 값은 null 그대로
        self.assertIsNone(L.live_doc(row("b", cid="00130000"), CMAP))  # 스팀 게임이 아님 → 안 냄

    def test_live_actions_latest(self):
        a, b = L.live_doc(row("a"), CMAP), L.live_doc(row("a", "2026-12-19T13:05:00Z", viewers=40), CMAP)
        acts = GL.live_actions([b, a])
        self.assertEqual(len(acts), 1)
        self.assertEqual((acts[0]["_index"], acts[0]["_id"], acts[0]["_source"]["viewer_count"]),
                         ("live-streams", "soop:a", 40))


class SurgeTest(unittest.TestCase):
    def doc(self, status, ratio=2.0):
        return {"app_id": 1, "status": status, "viewer_ratio": ratio, "viewers_now": 100, "players_now": 5000,
                "player_ratio": 1.3, "updated_at": "2026-12-19T15:05:00Z"}

    def test_surge_only_on_change(self):
        st = {}
        self.assertFalse(L.mark_surge(st, self.doc("hot"))["surge_started"])   # 처음은 모름 → 알리지 않음
        self.assertFalse(L.mark_surge(st, self.doc("hot"))["surge_started"])   # 계속 hot
        L.mark_surge(st, self.doc("stream"))
        self.assertTrue(L.mark_surge(st, self.doc("hot"))["surge_started"])    # stream → hot

    def test_loader_writes_alert(self):
        acts = GL.actions_for({**self.doc("hot"), "surge_started": True})
        self.assertEqual(len(acts), 3)
        self.assertNotIn("surge_started", acts[0]["doc"])
        alert = acts[2]
        self.assertEqual((alert["_index"], alert["_id"]), ("alerts", "1-surge-20261220"))
        self.assertEqual((alert["_source"]["type"], alert["_source"]["value"]), ("surge", 2.0))
        self.assertEqual(len(GL.actions_for({**self.doc("hot"), "surge_started": False})), 2)


if __name__ == "__main__":
    unittest.main()
