import unittest
from datetime import datetime, timedelta, timezone

from batch import pipeline_check as C

KST = timezone(timedelta(hours=9))


class PipelineCheckTest(unittest.TestCase):
    def test_judge_uses_first_known_stage(self):
        diffs, ok = C.judge({"collector_rows": 1000, "file_rows": 1000, "kafka_msgs": 1005, "hdfs_rows": 1000})
        self.assertEqual(diffs, {"file_rows": 0.0, "kafka_msgs": 0.005, "hdfs_rows": 0.0})
        self.assertTrue(ok)
        _, ok = C.judge({"collector_rows": 1000, "file_rows": 1000, "kafka_msgs": 900, "hdfs_rows": 1000})
        self.assertFalse(ok)                                   # 10% 빠짐

    def test_unknown_stage_is_skipped_not_zero(self):
        diffs, ok = C.judge({"collector_rows": 10, "file_rows": 10, "kafka_msgs": None, "hdfs_rows": 10})
        self.assertNotIn("kafka_msgs", diffs)
        self.assertTrue(ok)

    def test_zero_everywhere_is_ok(self):
        self.assertEqual(C.judge({"a": 0, "b": 0}), ({"b": 0.0}, True))
        self.assertEqual(C.judge({"a": 0, "b": 3})[1], False)

    def test_hours_to_check_waits_15_minutes(self):
        now = datetime(2026, 12, 20, 9, 10, tzinfo=timezone.utc)   # 한국 18:10
        hours = C.hours_to_check(now, 2)
        self.assertEqual(hours[0], datetime(2026, 12, 20, 16, tzinfo=KST))   # 17시는 18:15 전이라 아직
        self.assertEqual(hours[1], datetime(2026, 12, 20, 15, tzinfo=KST))

    def test_not_collected_hour_is_not_judged(self):
        d = C.doc("hourly", "prices", datetime(2026, 12, 20, 9, tzinfo=KST),
                  {"collector_rows": None, "file_rows": 0, "kafka_msgs": 0, "hdfs_rows": 0},
                  datetime(2026, 12, 20, tzinfo=timezone.utc), collected=False)
        self.assertIsNone(d["ok"])                             # 0건 정상이 아니라 모름
        self.assertFalse(d["collected"])

    def test_daily_doc(self):
        docs = C.daily_doc({"dt": "2026-12-19", "raw_prices": 10, "clean_prices": 10, "raw_stream_viewers": 5,
                            "clean_stream_viewers": 4}, datetime(2026, 12, 20, tzinfo=timezone.utc))
        sv = [d for d in docs if d["source"] == "stream_viewers"][0]
        self.assertEqual((sv["kind"], sv["ok"], sv["max_diff"]), ("daily", False, 0.2))


if __name__ == "__main__":
    unittest.main()
