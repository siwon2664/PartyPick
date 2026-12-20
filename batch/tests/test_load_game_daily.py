import math
import unittest

from batch import load_game_daily as L


class LoadGameDailyTest(unittest.TestCase):
    def test_docs_ids_nulls_and_ints(self):
        rows = [{"dt": "x", "app_id": 730.0, "players_peak": 1319565.0, "players_avg": 10.5,
                 "positive_ratio": math.nan, "new_reviews": None}]
        d = list(L.docs(rows, "2026-12-19", "2026-12-20T00:00:00Z", {"app_id", "players_peak", "new_reviews"}))[0]
        self.assertEqual(d["_id"], "730-2026-12-19")
        src = d["_source"]
        self.assertIsInstance(src["players_peak"], int)
        self.assertEqual(src["players_avg"], 10.5)
        self.assertIsNone(src["positive_ratio"])      # 모르는 값은 null (0이 아님)
        self.assertIsNone(src["new_reviews"])
        self.assertEqual(src["dt"], "2026-12-19")



if __name__ == "__main__":
    unittest.main()
