import unittest
from datetime import datetime, timezone

from batch import pipeline_check as C
from batch import quality as Q

GROUPS = [("twitch", "steam", 80, 8000), ("twitch", "not_game", 10, 1500), ("twitch", "unconfirmed", 6, 400),
          ("twitch", "unknown", 4, 100), ("soop", "steam", 5, None)]
TOTALS = {"stream_viewers": 105, "player_counts": 50, "prices": 0}
FAILS = {"stream_viewers": 2, "player_counts": 0}


class QualityTest(unittest.TestCase):
    def test_unmapped_is_unconfirmed_plus_unknown(self):
        q = Q.summarize(GROUPS, FAILS, TOTALS, [])
        tw = q["stream_viewers"]["twitch"]
        self.assertEqual((tw["rows"], tw["viewers"]), (100, 10000))
        self.assertEqual((tw["unmapped_rows"], tw["unmapped_viewers"]), (10, 500))
        self.assertEqual(tw["unmapped_ratio"], 0.1)
        self.assertEqual(tw["unmapped_viewer_ratio"], 0.05)
        self.assertEqual(tw["not_game"], {"rows": 10, "viewers": 1500})

    def test_missing_platform_is_left_out_and_zero_viewers_is_unknown_ratio(self):
        q = Q.summarize(GROUPS, FAILS, TOTALS, [])
        self.assertNotIn("chzzk", q["stream_viewers"])          # 그날 수집기가 안 돎 → 0으로 만들지 않음
        so = q["stream_viewers"]["soop"]
        self.assertEqual(so["unmapped_ratio"], 0.0)
        self.assertIsNone(so["unmapped_viewer_ratio"])          # 시청자 합이 0 → 모름

    def test_parse_ratio_null_when_no_rows(self):
        p = Q.summarize(GROUPS, FAILS, TOTALS, [])["parse"]
        self.assertEqual(p["stream_viewers"], {"rows": 105, "fail": 2, "fail_ratio": round(2 / 105, 6), "empty": {}})
        self.assertEqual(p["prices"], {"rows": 0, "fail": 0, "fail_ratio": None, "empty": {}})
        self.assertEqual(p["user_events"]["fail_ratio"], None)

    def test_docs_have_no_ok_and_one_per_platform_and_source(self):
        q = Q.summarize(GROUPS, FAILS, TOTALS, [])
        docs = Q.docs(q, "2026-12-20", "2026-12-19T15:00:00Z", "2026-12-21T00:00:00Z")
        self.assertEqual([d["source"] for d in docs],
                         ["stream_viewers/soop", "stream_viewers/twitch", "parse/stream_viewers", "parse/player_counts",
                          "parse/prices", "parse/reviews", "parse/user_events"])
        self.assertTrue(all(d["kind"] == "quality" and d["ok"] is None for d in docs))
        tw = docs[1]
        self.assertEqual((tw["unconfirmed_rows"], tw["unknown_rows"], tw["unmapped_viewer_ratio"]), (6, 4, 0.05))

    def test_pipeline_quality_docs_uses_kst_day_start(self):
        now = datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(C.quality_docs({"dt": "2026-12-20"}, now), [])     # 12/21 전에 만든 건수 파일
        q = Q.summarize(GROUPS, FAILS, TOTALS, [])
        docs = C.quality_docs({"dt": "2026-12-20", "quality": q}, now)
        self.assertEqual(docs[0]["hour_at"], "2026-12-19T15:00:00Z")
        self.assertEqual(docs[0]["checked_at"], "2026-12-21T00:00:00Z")

    def test_lines(self):
        out = Q.lines(Q.summarize(GROUPS, FAILS, TOTALS, [], {"prices": {"final": 0}}))
        self.assertIn("twitch 확인 전 시청자 5.0% (10/100줄)", out)
        self.assertIn("soop 확인 전 시청자 모름 (0/5줄)", out)
        self.assertEqual(out[-2], "변환 실패 {'stream_viewers': 2}")
        self.assertEqual(out[-1], "값 없음 없음")                 # 0인 항목은 빼고 셈

    def test_empty_is_separate_from_fail(self):
        q = Q.summarize(GROUPS + [("chzzk", "no_category", 7, 90)], {}, {"prices": 10},
                        [], {"prices": {"final": 3}, "stream_viewers": {"category_id": 7, "viewer_count": 0}})
        self.assertEqual(q["parse"]["prices"], {"rows": 10, "fail": 0, "fail_ratio": 0.0, "empty": {"final": 3}})
        self.assertEqual(q["parse"]["stream_viewers"]["empty"], {"category_id": 7})
        cz = q["stream_viewers"]["chzzk"]
        self.assertEqual((cz["unmapped_rows"], cz["unmapped_ratio"]), (0, 0.0))   # 카테고리 없음은 확인 전이 아님
        docs = Q.docs(q, "2026-12-20", "x", "y")
        self.assertEqual(docs[0]["no_category_rows"], 7)
        self.assertEqual([d["empty_rows"] for d in docs if d["source"] == "parse/prices"], [3])


if __name__ == "__main__":
    unittest.main()
