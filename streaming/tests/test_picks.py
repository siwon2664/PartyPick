import json
import unittest
from types import SimpleNamespace

import game_stats_loader as G
import pick_logic as L

NOW = L.to_ms("2026-12-20T09:00:00Z")      # 한국 12/20 18:00


def ev(typ, at, session="s1", run="r1", app=730):
    return {"event_id": f"{typ}-{at}-{session}", "session_id": session, "type": typ, "run_id": run, "app_id": app,
            "created_at": at}


class PickLogicTest(unittest.TestCase):
    def test_pick_minus_cancel(self):
        p = {}
        self.assertTrue(L.apply(p, ev("final_pick", "2026-12-20T08:00:00Z"), NOW))
        self.assertTrue(L.apply(p, ev("final_pick", "2026-12-20T08:01:00Z", session="s2"), NOW))
        self.assertTrue(L.apply(p, ev("final_pick_cancel", "2026-12-20T08:02:00Z"), NOW))
        self.assertEqual(L.count(p, NOW), 1)
        self.assertTrue(L.apply(p, ev("final_pick", "2026-12-20T08:03:00Z"), NOW))     # 다시 고름
        self.assertEqual(L.count(p, NOW), 2)

    def test_replay_and_late_events_do_not_double_count(self):
        p = {}
        pick, cancel = ev("final_pick", "2026-12-20T08:00:00Z"), ev("final_pick_cancel", "2026-12-20T08:05:00Z")
        L.apply(p, pick, NOW)
        L.apply(p, cancel, NOW)
        self.assertFalse(L.apply(p, pick, NOW))      # 다시 온 옛 선택은 취소를 되돌리지 않음
        L.apply(p, cancel, NOW)
        self.assertEqual(L.count(p, NOW), 0)

    def test_other_types_and_bad_rows_ignored(self):
        p = {}
        for t in ("click", "like", "wish_add"):
            self.assertFalse(L.apply(p, ev(t, "2026-12-20T08:00:00Z"), NOW))
        self.assertFalse(L.apply(p, {**ev("final_pick", "2026-12-20T08:00:00Z"), "session_id": None}, NOW))
        self.assertEqual(p, {})

    def test_time_formats(self):
        self.assertEqual(L.to_ms("2026-12-20T09:00:00.123456+00:00"), NOW + 123)
        self.assertEqual(L.to_ms("2026-12-20T18:00:00+09:00"), NOW)

    def test_window_is_7_kst_days(self):
        p = {}
        # 한국 12/14 00:00 (UTC 12/13 15:00)은 12/20 기준 7일 안, 그 1초 전은 밖
        self.assertTrue(L.apply(p, ev("final_pick", "2026-12-13T15:00:00Z"), NOW))
        self.assertFalse(L.apply(p, ev("final_pick", "2026-12-13T14:59:59Z", session="s2"), NOW))
        self.assertEqual(L.count(p, NOW), 1)
        midnight = L.next_kst_midnight(NOW)
        self.assertEqual(midnight, L.to_ms("2026-12-20T15:00:00Z"))
        self.assertEqual(L.count(p, midnight), 0)                       # 한국 12/21이 되면 빠짐
        self.assertEqual(L.prune(p, midnight), {})

    def test_make_doc_zero_is_zero(self):
        p = {}
        L.apply(p, ev("final_pick", "2026-12-20T08:00:00Z"), NOW)
        L.apply(p, ev("final_pick_cancel", "2026-12-20T08:01:00Z"), NOW)
        doc = L.make_doc(730, p, NOW)
        self.assertEqual(doc, {"app_id": 730, "final_picks_7d": 0, "picks_updated_at": "2026-12-20T09:00:00Z"})
        self.assertEqual(json.loads(L.to_json(doc)), doc)


class LoaderPickTest(unittest.TestCase):
    def test_pick_actions_upsert_latest_with_name(self):
        docs = [{"app_id": 730, "final_picks_7d": 1, "picks_updated_at": "2026-12-20T09:00:00Z"},
                {"app_id": 730, "final_picks_7d": 2, "picks_updated_at": "2026-12-20T09:01:00Z"}]
        names = SimpleNamespace(get=lambda a: "Counter-Strike 2")
        a = G.pick_actions(docs, names)
        self.assertEqual(len(a), 1)
        self.assertTrue(a[0]["doc_as_upsert"])                       # 방송·동접이 없는 게임도 홈에 나와야 함
        self.assertEqual(a[0]["doc"], {"final_picks_7d": 2, "picks_updated_at": "2026-12-20T09:01:00Z",
                                       "name": "Counter-Strike 2"})

    def test_stats_message_null_does_not_erase_picks(self):
        up, _ = G.actions_for({"app_id": 730, "updated_at": "2026-12-20T09:00:00Z", "final_picks_7d": None})
        self.assertNotIn("final_picks_7d", up["doc"])


if __name__ == "__main__":
    unittest.main()
