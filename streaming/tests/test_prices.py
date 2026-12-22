"""가격 반영·할인 시작 규칙과 적재 시험 (Flink·Elasticsearch 없이)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_stats_loader as GL  # noqa: E402
import price_logic as P  # noqa: E402


def msg(at, final=11000, pct=0.0):
    return {"app_id": 1966720, "currency": "KRW", "initial": 11000, "final": final, "discount_pct": pct,
            "polled_at": at, "discount_end_at": None}


class StepTest(unittest.TestCase):
    def test_sale_start_once(self):
        last, d = P.step(None, msg("2026-12-19T12:10:00Z"))
        self.assertFalse(d["sale_started"])                           # 처음 본 게임은 알리지 않음
        last, d = P.step(last, msg("2026-12-19T13:10:00Z", 7700, 0.3))
        self.assertTrue(d["sale_started"])
        self.assertEqual((d["price_krw"], d["discount_pct"], d["prev_discount_pct"]), (7700, 0.3, 0.0))
        last, d = P.step(last, msg("2026-12-19T14:10:00Z", 7700, 0.3))
        self.assertFalse(d["sale_started"])                           # 할인이 이어지는 중
        same, d = P.step(last, msg("2026-12-19T14:10:00Z", 7700, 0.3))
        self.assertIsNone(d)                                          # Kafka 중복
        self.assertIs(same, last)

    def test_unknown_previous_price(self):
        last, _ = P.step(None, msg("2026-12-19T12:10:00Z", None, None))
        _, d = P.step(last, msg("2026-12-19T13:10:00Z", 7700, 0.3))
        self.assertFalse(d["sale_started"])


class LoaderTest(unittest.TestCase):
    def test_price_actions(self):
        doc = {"app_id": 1966720, "price_krw": 7700, "initial_krw": 11000, "discount_pct": 0.3,
               "discount_end_at": None, "price_updated_at": "2026-12-19T15:10:00Z", "sale_started": True}
        up, alert = GL.price_actions(doc)
        self.assertEqual((up["_op_type"], up["_index"], up["_id"]), ("update", "games", "1966720"))
        self.assertEqual(up["doc"], {"price_krw": 7700, "discount_pct": 0.3, "price_updated_at": "2026-12-19T15:10:00Z",
                                     "initial_krw": 11000, "discount_end_at": None})
        self.assertNotIn("doc_as_upsert", up)                         # games에 없는 게임은 새로 만들지 않음
        self.assertEqual(alert["_id"], "1966720-sale_start-20261220")  # 한국 날짜
        self.assertEqual(alert["_source"]["value"], 0.3)
        self.assertEqual(GL.price_actions({**doc, "price_krw": None, "sale_started": False}), [])

    def test_latest_prices_keeps_sale_start(self):
        a = {"app_id": 1, "price_updated_at": "2026-12-19T12:10:00Z", "sale_started": True}
        b = {"app_id": 1, "price_updated_at": "2026-12-19T13:10:00Z", "sale_started": False}
        out = GL.latest_prices([a, b])
        self.assertEqual(out, [b, a])


if __name__ == "__main__":
    unittest.main()
