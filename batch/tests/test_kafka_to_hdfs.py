import gzip
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from batch import kafka_to_hdfs as K
from batch.tests.test_raw_to_hdfs import FakeHdfs


def utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def ms(s):
    return int(utc(s).timestamp() * 1000)


class FakeConsumer:
    """파티션마다 [(시각 ms, 값)]. offsets_for_times·end_offsets·assign·seek·poll만 흉내 낸다."""

    def __init__(self, parts):
        self.parts, self.tp, self.pos = parts, None, 0

    def partitions_for_topic(self, topic):
        return set(self.parts)

    def offsets_for_times(self, query):
        out = {}
        for tp, t in query.items():
            msgs = self.parts[tp.partition]
            i = next((i for i, (at, _) in enumerate(msgs) if at >= t), None)
            out[tp] = None if i is None else SimpleNamespace(offset=i)
        return out

    def end_offsets(self, tps):
        return {tp: len(self.parts[tp.partition]) for tp in tps}

    def assign(self, tps):
        self.tp = tps[0]

    def seek(self, tp, offset):
        self.pos = offset

    def poll(self, timeout_ms, max_records):
        msgs = self.parts[self.tp.partition][self.pos:self.pos + 2]
        recs = [SimpleNamespace(offset=self.pos + i, value=v) for i, (_, v) in enumerate(msgs)]
        self.pos += len(recs)
        return {self.tp: recs} if recs else {}


class KafkaToHdfsTest(unittest.TestCase):
    def test_hours_skip_unfinished(self):
        h = K.hours(utc("2026-12-20T07:10"))       # 한국 16:10 → 15시는 16:15가 지나야
        self.assertEqual(h[-1].strftime("%d %H"), "20 14")
        self.assertGreaterEqual(h[0], utc("2026-12-20T07:10") - K.KEEP)   # Kafka 보관 안만
        self.assertEqual(len(set(h)), len(h))

    def test_upload_by_kst_hour(self):
        c = FakeConsumer({
            0: [(ms("2026-12-20T05:10"), b'{"event_id":"a"}'), (ms("2026-12-20T05:50"), b'{"event_id":"b"}'),
                (ms("2026-12-20T06:05"), b'{"event_id":"c"}'), (ms("2026-12-20T06:59"), b'{"event_id":"d"}'),
                (ms("2026-12-20T06:59"), b'{"event_id":"e"}')],
            1: [(ms("2026-12-20T05:30"), b'{"event_id":"f"}')]})
        hdfs = FakeHdfs()
        r = K.run(now=utc("2026-12-20T07:20"), hdfs=hdfs, consumer=c)
        self.assertEqual(r, {"files": 2, "rows": 6})
        got = gzip.decompress(hdfs.files["/raw/user_events/dt=2026-12-20/hour=14/part-0.jsonl.gz"]).splitlines()
        self.assertEqual(got, [b'{"event_id":"a"}', b'{"event_id":"b"}', b'{"event_id":"f"}'])   # 한국 14시
        got = gzip.decompress(hdfs.files["/raw/user_events/dt=2026-12-20/hour=15/part-0.jsonl.gz"]).splitlines()
        self.assertEqual(len(got), 3)

    def test_old_hours_only_if_missing(self):
        c = FakeConsumer({0: [(ms("2026-12-19T05:10"), b'{"event_id":"a"}')]})
        path = "/raw/user_events/dt=2026-12-19/hour=14/part-0.jsonl.gz"
        hdfs = FakeHdfs(have=[path])
        self.assertEqual(K.run(now=utc("2026-12-20T07:20"), hdfs=hdfs, consumer=c)["files"], 0)
        hdfs = FakeHdfs()
        self.assertEqual(K.run(now=utc("2026-12-20T07:20"), hdfs=hdfs, consumer=c)["files"], 1)

    def test_empty_topic_does_nothing(self):
        hdfs = FakeHdfs()
        self.assertEqual(K.run(now=utc("2026-12-20T07:20"), hdfs=hdfs, consumer=FakeConsumer({0: []})),
                         {"files": 0, "rows": 0})
        self.assertEqual(hdfs.writes, [])


if __name__ == "__main__":
    unittest.main()
