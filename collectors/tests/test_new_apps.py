import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from collectors import new_apps as N
from collectors.kafka_shipper import ROUTES

NOW = datetime(2026, 12, 20, 20, 30, tzinfo=timezone.utc)


class MessageTest(unittest.TestCase):
    def test_row(self):
        r = N.message({"appid": 3241660, "name": "R.E.P.O.", "last_modified": 1797757200}, "2026-12-20T20:30:00Z", {1})
        self.assertEqual(r, {"app_id": 3241660, "name": "R.E.P.O.", "last_modified": "2026-12-20T09:00:00Z",
                             "polled_at": "2026-12-20T20:30:00Z", "in_games": False})
        self.assertTrue(N.message({"appid": 1, "name": ""}, "t", {1})["in_games"])
        self.assertIsNone(N.message({"appid": 1}, "t", set())["last_modified"])   # 모르면 null
        self.assertIsNone(N.message({"name": "x"}, "t", set()))


class FakeFetcher(N.Fetcher):
    def __init__(self, pages, fail_at=None):
        super().__init__("k", {10}, interval=0)
        self.calls, self._pages, self.fail_at = [], pages, fail_at

    def pages(self, since):
        self.calls.append(since)
        for i, p in enumerate(self._pages):
            if i == self.fail_at:
                raise N.common.FetchError("http 500")
            yield p


class RunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        live = Path(self.dir.name)
        self.patches = [mock.patch.object(N.common, "LIVE", live)]
        for p in self.patches:
            p.start()
        self.state = N.State(live / N.STATE)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def test_first_run_7_days_then_moves_on(self):
        f = FakeFetcher([[{"appid": 10, "name": "a"}], [{"appid": 20, "name": "b"}]])
        status, rows = N.run_once(NOW, f, self.state)
        self.assertEqual((status, len(rows)), ("ok", 2))
        self.assertEqual(f.calls[0], int(NOW.timestamp()) - 7 * 86400)
        self.assertEqual([r["in_games"] for r in rows], [True, False])
        self.assertEqual(self.state.since(NOW), int(NOW.timestamp()))

    def test_failure_keeps_old_since(self):
        self.state.save(123)
        status, rows = N.run_once(NOW, FakeFetcher([[{"appid": 20}], []], fail_at=1), self.state)
        self.assertEqual((status, len(rows)), ("partial", 1))    # 받은 만큼은 남김
        self.assertEqual(self.state.since(NOW), 123)              # 다음에 같은 기준으로 다시

    def test_shipper_route(self):
        route = {folder: (topic, key) for folder, topic, key in ROUTES}["new_apps"]
        self.assertEqual((route[0], route[1]({"app_id": 5})), ("new-apps", "5"))


if __name__ == "__main__":
    unittest.main()
