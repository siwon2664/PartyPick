"""방송 수집기 시험. 네트워크 없이 돈다.

    python -X utf8 -m unittest discover -s collectors/tests -t .
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import requests

from collectors import common, stream_viewers as sv
from collectors.common import UTC

POLLED = "2026-12-19T06:05:00Z"
CONTRACT_KEYS = ["platform", "stream_id", "category_id", "category_name", "title", "viewer_count", "language",
                 "started_at", "polled_at", "channel_id", "channel_name", "thumbnail_url", "adult"]


class RowTest(unittest.TestCase):
    def test_twitch(self):
        r = sv.twitch_row({"id": "316877911282", "game_id": "52261088", "game_name": "Attack on Titan 3",
                           "title": "t", "viewer_count": 22626, "started_at": "2026-12-19T05:18:41Z",
                           "language": "ja"}, POLLED)
        self.assertEqual(list(r), CONTRACT_KEYS)
        self.assertEqual(r["category_id"], "52261088")
        self.assertEqual(r["started_at"], "2026-12-19T05:18:41Z")

    def test_twitch_no_category_is_null(self):
        r = sv.twitch_row({"id": "1", "game_id": "", "game_name": "", "viewer_count": 3}, POLLED)
        self.assertIsNone(r["category_id"])
        self.assertIsNone(r["category_name"])

    def test_chzzk_kst_to_utc_and_string_id(self):
        r = sv.chzzk_row({"liveId": 22842029, "liveTitle": "t", "concurrentUserCount": 50058,
                          "openDate": "2026-12-19 15:42:53", "categoryType": "GAME", "liveCategory": "Lost_Ark",
                          "liveCategoryValue": "로스트아크"}, POLLED)
        self.assertEqual(list(r), CONTRACT_KEYS)
        self.assertEqual(r["stream_id"], "22842029")
        self.assertEqual(r["started_at"], "2026-12-19T06:42:53Z")
        self.assertIsNone(r["language"])

    def test_soop_keeps_leading_zero_and_parses_count(self):
        r = sv.soop_row({"broad_no": "299417865", "broad_cate_no": "00040297", "broad_title": "t",
                         "total_view_cnt": "28269", "broad_start": "2026-12-19 13:31:39"},
                        POLLED, {"00040297": "R.E.P.O."})
        self.assertEqual(r["category_id"], "00040297")
        self.assertEqual(r["category_name"], "R.E.P.O.")
        self.assertEqual(r["viewer_count"], 28269)
        self.assertEqual(r["started_at"], "2026-12-19T04:31:39Z")

    def test_channel_fields(self):
        t = sv.twitch_row({"id": "1", "user_login": "abc", "user_name": "에이비씨", "is_mature": False,
                           "thumbnail_url": "https://x/live_abc-{width}x{height}.jpg"}, POLLED)
        self.assertEqual((t["channel_id"], t["channel_name"], t["adult"]), ("abc", "에이비씨", False))
        self.assertEqual(t["thumbnail_url"], "https://x/live_abc-440x248.jpg")
        c = sv.chzzk_row({"liveId": 1, "channelId": "c39", "channelName": "치지직", "adult": True,
                          "liveThumbnailImageUrl": "https://y/image_{type}.jpg"}, POLLED)
        self.assertEqual((c["channel_id"], c["adult"], c["thumbnail_url"]), ("c39", True, "https://y/image_480.jpg"))
        s = sv.soop_row({"broad_no": "2", "user_id": "bj", "user_nick": "비제이", "broad_grade": "19",
                         "broad_thumb": "//liveimg.sooplive.co.kr/m/2"}, POLLED, {})
        self.assertEqual((s["channel_id"], s["adult"], s["thumbnail_url"]), ("bj", True, "https://liveimg.sooplive.co.kr/m/2"))
        self.assertIsNone(sv.soop_row({"broad_no": "3"}, POLLED, {})["adult"])   # 모르면 null

    def test_soop_bad_count_is_null_not_zero(self):
        r = sv.soop_row({"broad_no": "1", "broad_cate_no": "00000001", "total_view_cnt": "abc"}, POLLED, {})
        self.assertIsNone(r["viewer_count"])
        self.assertIsNone(r["category_name"])

    def test_dedupe_keeps_first(self):
        a = sv.message("twitch", "1", None, None, "a", 5, None, None, POLLED)
        b = sv.message("twitch", "1", None, None, "b", 4, None, None, POLLED)
        c = sv.message("twitch", "2", None, None, "c", 3, None, None, POLLED)
        self.assertEqual([r["title"] for r in sv.dedupe([a, b, c])], ["a", "c"])


class TimeTest(unittest.TestCase):
    def test_next_tick(self):
        now = datetime(2026, 12, 19, 6, 3, 12, tzinfo=UTC)
        self.assertEqual(common.next_tick(now, 300), datetime(2026, 12, 19, 6, 5, tzinfo=UTC))
        on = datetime(2026, 12, 19, 6, 5, 0, tzinfo=UTC)
        self.assertEqual(common.next_tick(on, 300), datetime(2026, 12, 19, 6, 10, tzinfo=UTC))

    def test_partition_uses_kst_date_and_hour(self):
        p = common.partition_path("stream_viewers/soop", datetime(2026, 12, 19, 15, 5, tzinfo=UTC))
        self.assertEqual(p.parts[-3:], ("soop", "dt=2026-12-20", "hour=00.jsonl"))

    def test_bad_kst_is_none(self):
        self.assertIsNone(common.kst_naive_to_utc("2026/12/19"))
        self.assertIsNone(common.kst_naive_to_utc(None))


class SecretTest(unittest.TestCase):
    def test_connection_error_hides_url(self):
        e = requests.ConnectionError("https://openapi.sooplive.com/broad/list?client_id=SECRET")
        self.assertEqual(common.safe_error(e), "ConnectionError")

    def test_request_json_error_has_no_url(self):
        resp = mock.Mock(status_code=403, headers={}, content=b"{}")
        session = mock.Mock(request=mock.Mock(return_value=resp))
        with self.assertRaises(common.FetchError) as cm:
            common.request_json(session, "GET", "https://x/?client_id=SECRET")
        self.assertEqual(str(cm.exception), "http 403")
        self.assertNotIn("SECRET", str(cm.exception))

    def test_request_json_retries_5xx(self):
        bad = mock.Mock(status_code=503, headers={}, content=b"")
        good = mock.Mock(status_code=200, headers={}, content=json.dumps({"ok": 1}).encode())
        session = mock.Mock(request=mock.Mock(side_effect=[bad, good]))
        with mock.patch("collectors.common.time.sleep"):
            self.assertEqual(common.request_json(session, "GET", "https://x"), {"ok": 1})


class CycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(common, "LIVE", Path(self.tmp.name))
        self.patch.start()
        self.polled = datetime(2026, 12, 19, 6, 5, tzinfo=UTC)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def fake(self, rows, fail=False):
        class Fake:
            name = "soop"

            def fetch(self, polled_at, out):
                out.extend(sv.message("soop", str(i), "00040297", None, "t", 1, None, None, polled_at)
                           for i in rows)
                if fail:
                    raise common.FetchError("http 500")
        return Fake()

    def read_log(self):
        return [json.loads(x) for x in (Path(self.tmp.name) / "collection_log.jsonl").read_text("utf-8").splitlines()]

    def test_ok_writes_rows_and_log(self):
        status, rows = sv.run_cycle(self.fake([1, 2]), self.polled)
        self.assertEqual(status, "ok")
        f = Path(self.tmp.name) / "stream_viewers/soop/dt=2026-12-19/hour=15.jsonl"
        lines = [json.loads(x) for x in f.read_text("utf-8").splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual({x["polled_at"] for x in lines}, {"2026-12-19T06:05:00Z"})
        self.assertEqual(self.read_log(), [{"source": "stream_viewers/soop", "polled_at": "2026-12-19T06:05:00Z",
                                            "status": "ok", "row_count": 2}])

    def test_partial_keeps_rows_before_failure(self):
        status, rows = sv.run_cycle(self.fake([1, 2, 3], fail=True), self.polled)
        self.assertEqual((status, len(rows)), ("partial", 3))

    def test_fail_when_nothing(self):
        status, rows = sv.run_cycle(self.fake([], fail=True), self.polled)
        self.assertEqual((status, len(rows)), ("fail", 0))
        self.assertEqual(self.read_log()[0]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
