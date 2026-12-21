"""스팀 동접 수집기 시험. 네트워크 없이 돈다."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from collectors import common, player_counts as pc
from collectors.common import UTC

POLLED = "2026-12-19T09:00:00Z"


class ParseTest(unittest.TestCase):
    def test_ok(self):
        r = pc.parse(3241660, {"response": {"player_count": 8759, "result": 1}}, POLLED)
        self.assertEqual(r, {"app_id": 3241660, "player_count": 8759, "polled_at": POLLED})

    def test_missing_game_is_null(self):
        r = pc.parse(1, {"response": {"result": 42}}, POLLED)
        self.assertIsNone(r["player_count"])

    def test_zero_stays_zero(self):
        self.assertEqual(pc.parse(1, {"response": {"player_count": 0, "result": 1}}, POLLED)["player_count"], 0)


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "rank.json"
        self.cands = list(range(1, 1101))  # 처음 순위: 1, 2, 3, ...

    def tearDown(self):
        self.tmp.cleanup()

    def test_tiers_follow_initial_order_before_counts(self):
        r = pc.Ranking(self.cands, self.path)
        self.assertFalse(r.ready)
        self.assertEqual(r.tier("top50"), list(range(1, 51)))
        self.assertEqual(len(r.tier("next500")), 500)
        self.assertEqual(r.tier("next450"), list(range(551, 1001)))
        self.assertEqual(r.tier("rest"), list(range(1001, 1101)))

    def test_rerank_by_counts_unknown_last(self):
        r = pc.Ranking([1, 2, 3, 4], self.path)
        r.record([pc.message(4, 900, POLLED), pc.message(2, 0, POLLED), pc.message(3, None, POLLED)])
        r.rerank()
        # 4 (900) → 2 (0) → 1 (모름, 처음 순위 앞) → 3 (모름)
        self.assertEqual(r.order, [4, 2, 1, 3])

    def test_save_and_load(self):
        r = pc.Ranking(self.cands, self.path)
        r.record([pc.message(600, 12345, POLLED)])
        r.save(datetime(2026, 12, 19, 20, tzinfo=UTC))
        again = pc.Ranking(self.cands, self.path)
        self.assertTrue(again.ready)
        self.assertEqual(again.tier("top50")[0], 600)


class FetchTest(unittest.TestCase):
    def test_404_is_null_row_not_failure(self):
        f = pc.Fetcher()
        err = common.FetchError("http 404")
        err.status = 404
        with mock.patch("collectors.player_counts.request_json", side_effect=err):
            self.assertEqual(f.one(1205430, POLLED), {"app_id": 1205430, "player_count": None, "polled_at": POLLED})


    def test_failed_games_are_skipped_and_reported(self):
        f = pc.Fetcher(workers=2)

        def one(a, polled_at):
            if a == 2:
                raise common.FetchError("http 500")
            return pc.message(a, a * 10, polled_at)

        rows = []
        with mock.patch.object(f, "one", side_effect=one):
            with self.assertRaises(common.FetchError) as cm:
                f.fetch([1, 2, 3], POLLED, rows)
        self.assertEqual(sorted(r["app_id"] for r in rows), [1, 3])
        self.assertIn("1개 실패", str(cm.exception))


class TierCycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(common, "LIVE", Path(self.tmp.name))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_tier_writes_one_raw_place_and_logs_tier(self):
        ranking = pc.Ranking(list(range(1, 61)), Path(self.tmp.name) / "rank.json")
        fetcher = pc.Fetcher(workers=2)
        with mock.patch.object(fetcher, "one", side_effect=lambda a, p: pc.message(a, 1, p)):
            status, rows = pc.run_tier("top50", datetime(2026, 12, 19, 9, tzinfo=UTC), ranking, fetcher)
        self.assertEqual((status, len(rows)), ("ok", 50))
        f = Path(self.tmp.name) / "player_counts/dt=2026-12-19/hour=18.jsonl"
        self.assertEqual(len(f.read_text("utf-8").splitlines()), 50)
        log = json.loads((Path(self.tmp.name) / "collection_log.jsonl").read_text("utf-8"))
        self.assertEqual(log, {"source": "player_counts/top50", "polled_at": "2026-12-19T09:00:00Z",
                               "status": "ok", "row_count": 50})


class DailyTickTest(unittest.TestCase):
    def test_rest_runs_at_05_kst(self):
        every, offset = pc.TIERS["rest"][2:]
        tick = common.next_tick(datetime(2026, 12, 19, 9, 0, tzinfo=UTC), every, offset)
        self.assertEqual(tick, datetime(2026, 12, 19, 20, 0, tzinfo=UTC))  # 12/20 05:00 KST
        tick = common.next_tick(datetime(2026, 12, 19, 20, 0, tzinfo=UTC), every, offset)
        self.assertEqual(tick, datetime(2026, 12, 20, 20, 0, tzinfo=UTC))


if __name__ == "__main__":
    unittest.main()
