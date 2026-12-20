import gzip
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from batch import raw_to_hdfs as R


def utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


class FakeHdfs:
    def __init__(self, have=()):
        self.files = {p: b"" for p in have}
        self.writes = []

    def status(self, path, strict=False):
        return {} if path in self.files else None

    def write(self, path, data, overwrite):
        self.files[path] = data
        self.writes.append(path)


class RawToHdfsTest(unittest.TestCase):
    def test_hour_end_is_kst(self):
        # 한국 12/20 00시는 UTC 12/19 15:00~16:00
        self.assertEqual(R.hour_end("2026-12-20", "00"), utc("2026-12-19T16:00"))

    def test_decide(self):
        now = utc("2026-12-20T07:00")              # 한국 16:00
        self.assertEqual(R.decide("2026-12-20", "15", now), "skip")        # 16:15 전에는 안 올림
        self.assertEqual(R.decide("2026-12-20", "14", now), "upload")      # 최근 3시간은 늘 다시
        self.assertEqual(R.decide("2026-12-20", "09", now), "if_missing")  # 오래된 시간은 없을 때만
        self.assertEqual(R.decide("2026-12-19", "09", now, "2026-12-19"), "upload")
        self.assertEqual(R.decide("2026-12-20", "09", now, "2026-12-19"), "skip")

    def test_split_log_by_kst_hour(self):
        lines = [json.dumps({"source": "prices", "polled_at": "2026-12-19T15:10:00Z", "status": "ok"}),
                 json.dumps({"source": "prices", "polled_at": "2026-12-19T14:59:59Z", "status": "ok"}), "", "{bad"]
        out = R.split_log(lines)
        self.assertEqual(sorted(out), [("2026-12-19", "23"), ("2026-12-20", "00")])

    def test_run_uploads_settled_files_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            live = Path(tmp)
            d = live / "prices" / "dt=2026-12-20"
            d.mkdir(parents=True)
            (d / "hour=09.jsonl").write_bytes(b'{"app_id":1}\n{"app_id":2}\n')
            (d / "hour=15.jsonl").write_bytes(b'{"app_id":3}\n')   # 아직 안 끝남
            (live / "collection_log.jsonl").write_text(
                json.dumps({"source": "prices", "polled_at": "2026-12-20T00:10:00Z", "status": "ok"}) + "\n", "utf-8")
            fake = FakeHdfs()
            got = R.run(hdfs=fake, now=utc("2026-12-20T07:00"), live=live)
            self.assertEqual(got, {"files": 2, "rows": 3})
            path = "/raw/prices/dt=2026-12-20/hour=09/part-0.jsonl.gz"
            self.assertEqual(gzip.decompress(fake.files[path]).decode(), '{"app_id":1}\n{"app_id":2}\n')
            self.assertIn("/raw/collection_log/dt=2026-12-20/hour=09/part-0.jsonl.gz", fake.files)
            # 두 번째: 오래된 시간은 이미 있으니 다시 올리지 않음
            self.assertEqual(R.run(hdfs=fake, now=utc("2026-12-20T07:00"), live=live)["files"], 0)


if __name__ == "__main__":
    unittest.main()
