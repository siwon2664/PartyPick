"""games 색인 문서와 coplay 계산 시험. Elasticsearch 없이 돈다.

    python -X utf8 -m unittest discover -s batch/tests -t .
"""

import hashlib
import unittest

import numpy as np
import pandas as pd

from batch import coplay, games_index as gi
from batch.es import clean, mapping
from reco.make_eval_set import split_of as a_split_of

A_FIELDS = {"doc_text", "doc_hash", "doc_vector", "embedding_model", "doc_updated_at"}
NOW = "2026-12-19T10:00:00Z"


def row(**kw):
    base = {"app_id": 3241660, "name": "R.E.P.O.", "name_en": "R.E.P.O.", "is_candidate": True, "is_free": False,
            "release_date": pd.Timestamp("2025-02-26"), "genres": np.array(["Action"]), "tags_ko": np.array(["공포"]),
            "online_coop": True, "online_pvp": False, "local_multi": False, "max_players": 6, "review_count": 359771,
            "percent_positive": 96, "korean": True, "supported_languages": np.array(["English"]), "price_krw": 6950,
            "discount_pct": 35, "windows": True, "mac": False, "linux": None, "header_image": "https://x/h.jpg"}
    base.update(kw)
    return base


class SplitTest(unittest.TestCase):
    def test_same_as_a_code(self):
        for i in range(2000):
            h = hashlib.sha256(str(i).encode()).hexdigest()[:16]
            self.assertEqual(coplay.split_of(h), a_split_of(h))


class GamesDocTest(unittest.TestCase):
    def test_ratios_are_0_to_1(self):
        d = gi.to_doc(row(), "설명", NOW)
        self.assertEqual(d["positive_ratio"], 0.96)
        self.assertEqual(d["discount_pct"], 0.35)

    def test_no_a_fields(self):
        self.assertFalse(A_FIELDS & set(gi.to_doc(row(), None, NOW)))

    def test_fields_exist_in_mapping(self):
        props = set(mapping("games-v1")["mappings"]["properties"])
        self.assertLessEqual(set(gi.to_doc(row(), None, NOW)), props)
        self.assertLessEqual(A_FIELDS, props)

    def test_unknown_is_null_not_zero(self):
        d = gi.to_doc(row(max_players=None, percent_positive=None, price_krw=None, release_date=None), None, NOW)
        self.assertIsNone(d["max_players"])
        self.assertIsNone(d["positive_ratio"])
        self.assertIsNone(d["release_date"])
        self.assertIsNone(d["price_updated_at"])

    def test_aliases_and_platforms(self):
        d = gi.to_doc(row(name="Apex 레전드™", name_en="Apex Legends"), None, NOW)
        self.assertEqual(d["aliases"], ["Apex Legends"])
        self.assertEqual(d["platforms"], ["windows"])
        self.assertEqual(gi.to_doc(row(), None, NOW)["aliases"], [])

    def test_upsert_action(self):
        a = next(gi.actions([gi.to_doc(row(), None, NOW)]))
        self.assertEqual((a["_op_type"], a["_index"], a["doc_as_upsert"]), ("update", "games", True))

    def test_clean(self):
        self.assertIsNone(clean(float("nan")))
        self.assertIsNone(clean(pd.NA))
        self.assertEqual(clean(np.array(["a", None])), ["a"])


class CoplayTest(unittest.TestCase):
    """사용자 100명. 게임 1을 40명, 2를 30명 (그중 25명이 1도 함), 3을 60명 (1과는 무관하게 섞임)."""

    def setUp(self):
        rows = [(f"u{i}", 1) for i in range(40)]
        rows += [(f"u{i}", 2) for i in range(15, 45)]        # 1과 겹침 25명 (15~39)
        rows += [(f"u{i}", 3) for i in range(40, 100)]       # 1과 겹침 0명
        rows += [(f"u{i}", 3) for i in range(0, 0)]
        rows += [(f"u{i}", 4) for i in range(0, 40)]         # 1을 한 사람 전원이 함, 그러나 후보 아님
        self.played = pd.DataFrame(rows, columns=["user_hash", "app_id"])
        self.table = coplay.compute(self.played, 100, candidates=[1, 2, 3])

    def test_formula(self):
        r = self.table[(self.table.app_id == 1) & (self.table.other_app_id == 2)].iloc[0]
        self.assertEqual((r.n_both, r["sample"]), (25, 40))
        self.assertAlmostEqual(r.pct, 25 / 40)
        self.assertAlmostEqual(r.base_pct, 30 / 100)
        self.assertAlmostEqual(r.lift, (25 / 40) / 0.30)

    def test_filters(self):
        pairs = set(zip(self.table.app_id, self.table.other_app_id))
        self.assertNotIn((1, 3), pairs)   # 둘 다 한 사람 0명
        self.assertNotIn((1, 4), pairs)   # 후보가 아님
        self.assertNotIn((1, 1), pairs)   # 자기 자신
        self.assertTrue((self.table.n_both >= coplay.MIN_BOTH).all())
        self.assertTrue((self.table.lift > 1).all())

    def test_sample_threshold(self):
        small = pd.DataFrame([(f"u{i}", 9) for i in range(19)] + [(f"u{i}", 2) for i in range(19)],
                             columns=["user_hash", "app_id"])
        t = coplay.compute(pd.concat([self.played, small]), 100, candidates=[1, 2, 3])
        self.assertNotIn(9, set(t.app_id))  # 19명뿐인 게임은 A가 되지 않음

    def test_es_doc_shape(self):
        doc = next(coplay.to_es(self.table[self.table.app_id == 1], NOW))
        self.assertEqual(set(doc), {"app_id", "sample", "updated_at", "others"})
        self.assertEqual(set(doc["others"][0]), {"app_id", "pct", "base_pct", "lift", "n_both"})


if __name__ == "__main__":
    unittest.main()
