import unittest
from datetime import datetime, timezone

from collectors import reviews as R
from collectors.common import FetchError

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
T = int(NOW.timestamp())


def rv(rid, ts, up=True):
    return {"recommendationid": str(rid), "timestamp_created": ts, "voted_up": up, "language": "koreana",
            "review": "본문", "author": {"steamid": "765611", "playtime_at_review": 120}}


class FakeFetcher:
    """pages: {cursor: (리뷰들, 다음 cursor)}"""
    def __init__(self, pages, budget=100):
        self.pages, self.budget, self.used = pages, budget, 0

    def left(self):
        return self.budget - self.used

    def page(self, app_id, cursor):
        if self.used >= self.budget:
            raise FetchError("budget")
        self.used += 1
        return self.pages.get(cursor, ([], None))


class ReviewsTest(unittest.TestCase):
    def test_message_drops_text_and_author(self):
        m = R.message(10, rv(5, T), "2026-12-20T09:00:00Z")
        self.assertEqual(m, {"app_id": 10, "recommendation_id": "5", "voted_up": True, "playtime_at_review": 120,
                             "timestamp_created": "2026-12-20T09:00:00Z", "language": "koreana",
                             "polled_at": "2026-12-20T09:00:00Z"})
        self.assertNotIn("steamid", str(m))

    def test_first_visit_keeps_30_days_and_leaves_cursor(self):
        page = [rv(i, T - i * 3600) for i in range(99)] + [rv(999, T - 40 * 86400)]   # 마지막 하나는 40일 전
        st, rows = {}, []
        R.fetch_new(1, st, FakeFetcher({"*": (page, "c1")}), "p", rows, NOW)
        self.assertEqual(len(rows), 99)
        self.assertEqual(st["newest"], T)
        self.assertEqual(st["cursor"], "c1")

    def test_next_visit_takes_only_newer(self):
        st = {"newest": T, "newest_ids": ["0"], "done": True}
        page = [rv(3, T + 20), rv(2, T + 10), rv(0, T), rv(7, T - 5)]
        rows = []
        R.fetch_new(1, st, FakeFetcher({"*": (page, "c1")}), "p", rows, NOW)
        self.assertEqual([r["recommendation_id"] for r in rows], ["3", "2"])
        self.assertEqual((st["newest"], st["newest_ids"]), (T + 20, ["3"]))

    def test_fill_stops_at_30_days(self):
        st = {"newest": T, "cursor": "c1", "done": False}
        pages = {"c1": ([rv(1, T - 86400), rv(2, T - 31 * 86400)], "c2"), "c2": ([rv(3, T - 32 * 86400)], None)}
        rows, f = [], FakeFetcher(pages)
        R.fill_old(1, st, f, "p", rows, NOW)
        self.assertEqual([r["recommendation_id"] for r in rows], ["1"])
        self.assertTrue(st["done"])
        self.assertEqual(f.used, 1)

    def test_plan_spreads_next500_over_an_hour(self):
        c = R.Collector.__new__(R.Collector)
        order = list(range(1000))
        seen = set()
        for m in range(0, 60, 10):
            new, fill = c.plan(order, datetime(2026, 12, 20, 9, m, tzinfo=timezone.utc))
            self.assertEqual(new[:50], list(range(50)))
            seen |= set(new[50:])
            self.assertEqual(len(fill), 550)
        self.assertEqual(seen, set(range(50, 550)))


if __name__ == "__main__":
    unittest.main()
