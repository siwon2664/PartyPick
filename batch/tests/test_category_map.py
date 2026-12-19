"""매핑 표 잇기 규칙 시험. 파일·DB 없이 돈다.

    python -X utf8 -m unittest discover -s batch/tests -t .
"""

import tempfile
import unittest
from pathlib import Path

from batch import category_map as cm

NOW = "2026-12-19T12:00:00Z"
BY_NAME = {"repo": [(True, 359771, 3241660)], "lethalcompany": [(True, 412602, 1966720)],
           "poker": [(False, 10, 999)], "peak": [(True, 100, 1), (True, 200000, 3527290)]}
IGDB_OF = {3241660: 332780, 1966720: 212089}
CTX = (BY_NAME, IGDB_OF, {"1294658629": 332780, "21779": 115}, {332780: 3241660},
       {"00040000": None, "00040297": "00040000", "00130000": None, "00040019": "00040000"},
       {"talk": "ETC", "League_of_Legends": "GAME"})


def build(names, manual=None):
    df = cm.build(names, CTX, manual or {}, NOW)
    return {(r.platform, r.category_id): r for r in df.itertuples()}


class NormTest(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(cm.norm("R.E.P.O."), "repo")
        self.assertEqual(cm.norm("Lethal_Company"), "lethalcompany")
        self.assertEqual(cm.norm("리썰 컴퍼니"), "리썰컴퍼니")
        self.assertEqual(cm.norm("ＰＥＡＫ"), "peak")
        self.assertEqual(cm.norm(None), "")


class AutoTest(unittest.TestCase):
    def test_four_states(self):
        r = build({("twitch", "1294658629"): "R.E.P.O.", ("twitch", "21779"): "League of Legends",
                   ("chzzk", "talk"): "talk", ("twitch", "555"): "Poker"})
        self.assertEqual((r["twitch", "1294658629"].is_game, r["twitch", "1294658629"].app_id), (True, 3241660))
        self.assertEqual(r["twitch", "1294658629"].igdb_id, 332780)
        self.assertTrue(r["twitch", "21779"].is_game)            # 스팀에 없는 게임
        self.assertTrue(r["twitch", "21779"].app_id is None or str(r["twitch", "21779"].app_id) == "<NA>")
        self.assertFalse(r["chzzk", "talk"].is_game)            # 게임이 아님
        self.assertTrue(str(r["twitch", "555"].is_game) == "<NA>")  # 확인 전: 이름이 같아도 잇지 않음

    def test_chzzk_english_id_and_soop_tree(self):
        r = build({("chzzk", "Lethal_Company"): "리썰 컴퍼니", ("soop", "00040297"): "R.E.P.O.",
                   ("soop", "00130000"): "토크/캠방", ("soop", "00040000"): "게임", ("soop", "00040019"): "리그 오브 레전드",
                   ("chzzk", "League_of_Legends"): "리그 오브 레전드"})
        self.assertEqual(r["chzzk", "Lethal_Company"].app_id, 1966720)
        self.assertEqual(r["soop", "00040297"].app_id, 3241660)
        self.assertFalse(r["soop", "00130000"].is_game)
        self.assertFalse(r["soop", "00040000"].is_game)          # "게임"은 여러 게임 묶음
        self.assertTrue(r["soop", "00040019"].is_game)
        self.assertTrue(r["chzzk", "League_of_Legends"].is_game)

    def test_many_same_name_picks_most_reviewed(self):
        r = build({("chzzk", "PEAK"): "피크"})
        self.assertEqual(r["chzzk", "PEAK"].app_id, 3527290)
        self.assertAlmostEqual(float(r["chzzk", "PEAK"].confidence), 0.6)

    def test_category_id_stays_string(self):
        r = build({("soop", "00040297"): "R.E.P.O."})
        self.assertIn(("soop", "00040297"), r)


class ManualTest(unittest.TestCase):
    def test_manual_wins_and_adds(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.csv"
            p.write_text("platform,category_id,category_name,is_game,app_id,note\n"
                         "chzzk,talk,talk,,1966720,\n"
                         "soop,00040162,리썰 컴퍼니,true,1966720,\n"
                         "twitch,509658,Just Chatting,false,,\n", "utf-8")
            manual = cm.load_manual(p)
        r = build({("chzzk", "talk"): "talk", ("twitch", "509658"): "Just Chatting"}, manual)
        self.assertEqual((r["chzzk", "talk"].is_game, r["chzzk", "talk"].app_id, r["chzzk", "talk"].method),
                         (True, 1966720, "manual"))               # app_id가 있으면 게임
        self.assertFalse(r["twitch", "509658"].is_game)
        self.assertEqual(r["soop", "00040162"].igdb_id, 212089)  # 수집에 아직 없어도 들어감

    def test_aliases(self):
        df = cm.build({("chzzk", "Lethal_Company"): "리썰 컴퍼니", ("twitch", "1294658629"): "R.E.P.O."}, CTX, {}, NOW)
        self.assertEqual(cm.category_aliases(df), {1966720: {"리썰 컴퍼니"}, 3241660: {"R.E.P.O."}})


if __name__ == "__main__":
    unittest.main()
