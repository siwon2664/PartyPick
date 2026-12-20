"""static_clean의 Spark 밖 부분 시험 (원본 올리기, coplay 나눠 계산). Spark 부분은 B 컴퓨터에서 실제 데이터로 대조했다 (README 3.7).

    python -X utf8 -m unittest discover -s batch/tests -t .
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from batch import coplay, static_clean as sc


class FakeHdfs:
    def __init__(self, have=()):
        self.files, self.moves = set(have), []

    def status(self, path, strict=False):
        return {} if path in self.files else None

    def makedirs(self, path):
        pass

    def upload(self, path, local, overwrite):
        self.files.add(path)

    def rename(self, a, b):
        self.files.discard(a)
        self.files.add(b)
        self.moves.append(b)


class UploadTest(unittest.TestCase):
    def test_only_missing_and_atomic(self):
        have = {"/raw/static/games/v=20261216/games.parquet"}
        fs = FakeHdfs(have)
        with TemporaryDirectory() as d:
            done = sc.upload("20261216", data=Path(d), hdfs=fs)
        self.assertEqual(done, {"games": "있음", "games_text": "올림", "owned_games": "올림"})
        self.assertFalse([f for f in fs.files if f.endswith(".tmp")])   # 다 올린 뒤 이름을 바꿔 반쯤 올린 파일이 안 보임
        self.assertEqual(len(fs.moves), 2)


class ChunkTest(unittest.TestCase):
    def test_chunks_give_same_table(self):
        """A 게임을 1개씩 나눠 (Spark 작업 하나에 하나) 계산해도 한 번에 한 것과 같다."""
        rows = [(f"u{i}", g) for g in range(1, 7) for i in range(100) if (i * g) % 7 < 4]
        played = pd.DataFrame(rows, columns=["user_hash", "app_id"])
        old_chunk, old_min = coplay.CHUNK, coplay.MIN_BOTH
        try:
            coplay.MIN_BOTH = 5
            whole = coplay.compute(played, 120, [1, 2, 3, 4, 5, 6])
            coplay.CHUNK = 1
            parts = coplay.compute(played, 120, [1, 2, 3, 4, 5, 6])
        finally:
            coplay.CHUNK, coplay.MIN_BOTH = old_chunk, old_min
        self.assertGreater(len(whole), 0)
        pd.testing.assert_frame_equal(whole, parts)


if __name__ == "__main__":
    unittest.main()
