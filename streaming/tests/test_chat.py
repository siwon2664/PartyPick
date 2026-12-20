import unittest

import chat_logic as L
import game_stats_loader as G

M = L.parse_ts("2026-12-20T09:00:00Z")


class ChatLogicTest(unittest.TestCase):
    def test_sum_channels_once(self):
        mins = {}
        self.assertTrue(L.add(mins, M, "a", 10, 0))
        self.assertTrue(L.add(mins, M, "b", 0, 0))
        self.assertFalse(L.add(mins, M, "a", 10, 0))            # Kafka 중복
        self.assertEqual(L.make_doc(730, M, mins[M]),
                         {"app_id": 730, "chat_per_min": 10, "chat_channels": 2, "chat_minute": "2026-12-20T09:00:00Z"})

    def test_closed_minutes_and_keep(self):
        mins = {}
        self.assertFalse(L.add(mins, M, "a", 1, M))             # 이미 낸 1분
        for i in range(5):
            L.add(mins, M + 60 * i, "a", 1, 0)
        self.assertEqual(sorted(mins), [M + 120, M + 180, M + 240])

    def test_gone_is_null_not_zero(self):
        d = L.gone_doc(730, M)
        self.assertIsNone(d["chat_per_min"])
        self.assertEqual(d["chat_channels"], 0)


class LoaderChatTest(unittest.TestCase):
    def test_chat_actions_write_null_and_no_upsert(self):
        docs = [{"app_id": 1, "chat_per_min": 5, "chat_channels": 1, "chat_minute": "2026-12-20T09:00:00Z"},
                {"app_id": 1, "chat_per_min": None, "chat_channels": 0, "chat_minute": "2026-12-20T09:00:00Z"}]
        a = G.chat_actions(docs)
        self.assertEqual(len(a), 1)
        self.assertNotIn("doc_as_upsert", a[0])
        self.assertIsNone(a[0]["doc"]["chat_per_min"])           # 채널이 없어지면 null로 고침


if __name__ == "__main__":
    unittest.main()
