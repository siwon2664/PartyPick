import unittest
from datetime import datetime, timezone

import game_stats_loader as G
import review_logic as L

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
D = L.today(NOW)


def msg(rid, day_offset, up=True):
    t = datetime.fromtimestamp((D - day_offset) * 86400 + 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"app_id": 1, "recommendation_id": str(rid), "voted_up": up, "timestamp_created": t}


class ReviewLogicTest(unittest.TestCase):
    def test_ratio_over_30_days(self):
        days = {}
        for i in range(8):
            L.add(days, msg(i, i), D)
        L.add(days, msg(100, 1, up=False), D)
        L.add(days, msg(101, 2, up=False), D)
        self.assertFalse(L.add(days, msg(200, 30), D))          # 30일 밖
        self.assertFalse(L.add(days, {**msg(201, 0), "voted_up": None}, D))
        self.assertEqual(L.summary(days, D), (0.8, 10))

    def test_too_few_is_null_not_zero(self):
        days = {}
        L.add(days, msg(1, 0, up=False), D)
        doc = L.make_doc(1, days, NOW)
        self.assertIsNone(doc["recent_positive_ratio"])
        self.assertEqual(doc["recent_reviews_30d"], 1)

    def test_window_slides(self):
        days = {}
        for i in range(10):
            L.add(days, msg(i, 29), D)
        self.assertEqual(L.summary(days, D)[1], 10)
        L.prune(days, D + 1)                                      # 하루 지나면 빠짐
        self.assertEqual(L.summary(days, D + 1), (None, 0))


class LoaderReviewTest(unittest.TestCase):
    def test_review_actions_update_only_review_fields(self):
        docs = [{"app_id": 1, "recent_positive_ratio": 0.5, "recent_reviews_30d": 10, "reviews_updated_at": "2026-12-20T09:00:00Z"},
                {"app_id": 1, "recent_positive_ratio": 0.9, "recent_reviews_30d": 12, "reviews_updated_at": "2026-12-20T09:01:00Z"}]
        a = G.review_actions(docs)
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["_op_type"], "update")
        self.assertNotIn("doc_as_upsert", a[0])                  # 리뷰만으로 문서를 만들지 않음
        self.assertEqual(a[0]["doc"]["recent_positive_ratio"], 0.9)

    def test_missing_doc_is_not_an_error(self):
        errs = [{"update": {"status": 404}}, {"update": {"status": 400}}]
        self.assertEqual(G.real_errors(errs), [{"update": {"status": 400}}])


if __name__ == "__main__":
    unittest.main()
