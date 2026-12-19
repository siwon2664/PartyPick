"""가격 수집기 시험 (네트워크 없이).

    python -X utf8 -m unittest discover -s collectors/tests -t .
"""

import unittest
from unittest.mock import patch

from collectors import prices as P
from collectors.common import FetchError

AT = "2026-12-19T12:10:00Z"
REPO = {"id": 3241660, "success": 1, "best_purchase_option": {
    "final_price_in_cents": "695000", "original_price_in_cents": "1070000", "discount_pct": 35,
    "active_discounts": [{"discount_end_date": 1799085600}]}}
LETHAL = {"id": 1966720, "success": 1, "best_purchase_option": {"final_price_in_cents": "1100000"}}
CS2 = {"id": 730, "success": 1, "is_free": True}
SOON = {"id": 5, "success": 1}
GONE = {"id": 1599340, "success": 15}


class MessageTest(unittest.TestCase):
    def test_discounted(self):
        m = P.message(3241660, REPO, AT)
        self.assertEqual(list(m), ["app_id", "currency", "initial", "final", "discount_pct", "polled_at",
                                   "discount_end_at"])
        self.assertEqual((m["initial"], m["final"], m["discount_pct"]), (10700, 6950, 0.35))
        self.assertEqual(m["currency"], "KRW")
        self.assertEqual(m["discount_end_at"], "2027-01-04T18:00:00Z")

    def test_no_discount_free_unknown_missing(self):
        m = P.message(1966720, LETHAL, AT)
        self.assertEqual((m["initial"], m["final"], m["discount_pct"], m["discount_end_at"]), (11000, 11000, 0.0, None))
        m = P.message(730, CS2, AT)
        self.assertEqual((m["initial"], m["final"], m["discount_pct"]), (0, 0, 0.0))
        m = P.message(5, SOON, AT)                                   # 살 수 없음 → 모르는 값
        self.assertEqual((m["initial"], m["final"], m["discount_pct"]), (None, None, None))
        self.assertIsNone(P.message(1599340, GONE, AT))              # 한국 상점에 없음


class FetchTest(unittest.TestCase):
    def test_batches_and_partial(self):
        f = P.Fetcher(interval=0)
        calls = []

        def batch(ids):
            calls.append(len(ids))
            if len(calls) == 2:
                raise FetchError("http 502")
            return [{"id": a, "success": 1, "is_free": True} for a in ids]

        rows = []
        with patch.object(f, "batch", batch), self.assertRaises(FetchError):
            f.fetch(list(range(1, 251)), AT, rows)
        self.assertEqual(calls, [100, 100, 50])
        self.assertEqual(len(rows), 150)                             # 실패한 묶음만 빠짐

    def test_order_mismatch_drops_batch(self):
        f = P.Fetcher(interval=0)
        rows = []
        with patch.object(f, "batch", lambda ids: [{"id": 999, "success": 1, "is_free": True}] * len(ids)), \
                self.assertRaises(FetchError):
            f.fetch([1, 2], AT, rows)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
