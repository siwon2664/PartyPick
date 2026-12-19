"""파일 → Kafka 보내기 시험. 가짜 producer로 돈다 (Kafka 없이)."""

import json
import tempfile
import unittest
from pathlib import Path

from collectors import kafka_shipper as ks

SV = {"platform": "soop", "stream_id": "1", "category_id": "00040297", "category_name": None, "title": "t",
      "viewer_count": 3, "language": None, "started_at": None, "polled_at": "2026-12-19T09:05:00Z"}
PC = {"app_id": 3241660, "player_count": 8759, "polled_at": "2026-12-19T09:05:00Z"}


class FakeFuture:
    def __init__(self, fail):
        self.fail = fail

    def get(self, timeout=None):
        if self.fail:
            raise RuntimeError("KafkaTimeoutError")


class FakeProducer:
    def __init__(self, fail=False, fail_from=None):
        self.sent, self.fail, self.fail_from = [], fail, fail_from

    def send(self, topic, value, key, timestamp_ms):
        self.sent.append((topic, key.decode(), json.loads(value), timestamp_ms))
        broken = self.fail or (self.fail_from is not None and len(self.sent) > self.fail_from)
        return FakeFuture(broken)

    def flush(self, timeout=None):
        pass


def line(m):
    return json.dumps(m, ensure_ascii=False, separators=(",", ":")) + "\n"


class ShipperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.live = Path(self.tmp.name)
        self.sv = self.live / "stream_viewers/soop/dt=2026-12-19/hour=18.jsonl"
        self.pc = self.live / "player_counts/dt=2026-12-19/hour=18.jsonl"
        for p in (self.sv, self.pc):
            p.parent.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, text):
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_topics_keys_and_time(self):
        self.write(self.sv, line(SV) + line({**SV, "stream_id": "2", "category_id": None}))
        self.write(self.pc, line(PC))
        p = FakeProducer()
        self.assertEqual(ks.Shipper(p, self.live).ship_all(), (3, 0))
        got = {(t, k) for t, k, _, _ in p.sent}
        self.assertEqual(got, {("stream-viewers", "soop:00040297"), ("stream-viewers", "soop:"),
                               ("player-counts", "3241660")})
        self.assertEqual(p.sent[0][3], 1797671100000)  # 2026-12-19T09:05:00Z

    def test_value_is_the_file_line(self):
        self.write(self.pc, line(PC))
        p = FakeProducer()
        ks.Shipper(p, self.live).ship_all()
        self.assertEqual(p.sent[0][2], PC)

    def test_resume_without_duplicates(self):
        self.write(self.pc, line(PC))
        ks.Shipper(FakeProducer(), self.live).ship_all()
        self.write(self.pc, line({**PC, "app_id": 1}))
        p = FakeProducer()
        ks.Shipper(p, self.live).ship_all()  # 새로 켠 것처럼: 상태 파일에서 이어서
        self.assertEqual([m["app_id"] for _, _, m, _ in p.sent], [1])

    def test_half_written_line_waits(self):
        self.write(self.pc, line(PC) + '{"app_id":2,"player')
        p = FakeProducer()
        s = ks.Shipper(p, self.live)
        s.ship_all()
        self.assertEqual(len(p.sent), 1)
        self.write(self.pc, '_count":5,"polled_at":"2026-12-19T09:05:00Z"}\n')
        s.ship_all()
        self.assertEqual([m["app_id"] for _, _, m, _ in p.sent], [3241660, 2])

    def test_failure_keeps_position(self):
        self.write(self.pc, line(PC))
        with self.assertRaises(RuntimeError):
            ks.Shipper(FakeProducer(fail=True), self.live).ship_all()
        p = FakeProducer()
        ks.Shipper(p, self.live).ship_all()
        self.assertEqual(len(p.sent), 1)  # 실패한 줄을 다시 보낸다

    def test_failure_in_middle_resends_only_the_rest(self):
        self.write(self.pc, "".join(line({**PC, "app_id": i}) for i in range(5)))
        with self.assertRaises(RuntimeError):
            ks.Shipper(FakeProducer(fail_from=2), self.live).ship_all()  # 앞 2줄만 성공
        p = FakeProducer()
        ks.Shipper(p, self.live).ship_all()
        self.assertEqual([m["app_id"] for _, _, m, _ in p.sent], [2, 3, 4])

    def test_broken_line_skipped(self):
        self.write(self.pc, "not json\n" + line(PC))
        p = FakeProducer()
        self.assertEqual(ks.Shipper(p, self.live).ship_all(), (1, 1))


if __name__ == "__main__":
    unittest.main()
