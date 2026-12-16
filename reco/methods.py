"""추천 방식: 인기순 기준선, 점수 방식(태그 취향 + 인기 → 개인 순위 → 파티 합산).

사용자 입력은 보유 게임 목록 (app_id, weight). weight = 그 게임 보유자 안에서의 플레이 시간 백분위(0~1),
안 해 본 게임은 0. 플탐 절대값 대신 백분위를 쓰는 이유: 게임마다 한 판 길이가 달라서.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

DATA = Path(__file__).resolve().parents[1] / "data"


class Recommender:
    def __init__(self, data: Path = DATA):
        games = pd.read_parquet(data / "01_games/games.parquet",
                                columns=["app_id", "is_candidate", "review_count"])
        cand = games[games.is_candidate]
        self.cand_ids = cand.app_id.to_numpy()
        pop = np.log1p(cand.review_count.fillna(0).to_numpy())
        self.pop = pop / pop.max()                      # 0~1, 리뷰 수 로그 스케일

        # 게임 × 태그 행렬 (모든 게임). 싱글 게임도 취향 계산에는 쓰여야 해서 후보만으로 자르지 않는다.
        t = pd.read_parquet(data / "01_games/game_tags.parquet",
                            columns=["app_id", "rank", "tag_id", "in_top20"])
        t = t[t.in_top20].dropna(subset=["tag_id", "rank"]).drop_duplicates(["app_id", "tag_id"])
        app_codes, apps = pd.factorize(t.app_id)
        tag_codes, _ = pd.factorize(t.tag_id)
        w = (21 - t["rank"].to_numpy()) / 20            # 1위 태그 1.0 ~ 20위 0.05
        m = sparse.csr_matrix((w, (app_codes, tag_codes)), shape=(len(apps), tag_codes.max() + 1))
        norm = np.sqrt(m.multiply(m).sum(axis=1)).A1
        self.tags = sparse.diags(1 / np.maximum(norm, 1e-9)) @ m   # 행마다 길이 1
        self.row = pd.Series(np.arange(len(apps)), index=apps)
        self.cand_tags = self.tags[self.row[self.cand_ids].to_numpy()]   # 후보는 모두 태그가 있다 (데이터 확인)

    def _not_owned(self, owned_apps) -> np.ndarray:
        return ~np.isin(self.cand_ids, list(owned_apps))

    def popularity(self, owned_apps, k: int = 10) -> np.ndarray:
        s = np.where(self._not_owned(owned_apps), self.pop, -np.inf)
        return self.cand_ids[np.argsort(-s, kind="stable")[:k]]

    def user_score(self, apps, weights, alpha: float) -> np.ndarray:
        """후보 게임마다 이 사용자와 맞는 정도 (태그 코사인 + α·인기)."""
        r = self.row.reindex(apps)
        ok = r.notna().to_numpy()
        profile = sparse.csr_matrix(np.asarray(weights)[ok]) @ self.tags[r[ok].astype(int)]
        profile = profile.toarray().ravel()
        profile /= max(np.linalg.norm(profile), 1e-9)
        return self.cand_tags @ profile + alpha * self.pop

    def party(self, members, alpha=1.5, lam=1.0, tau=0.5, k: int = 10, shortlist: int = 200) -> np.ndarray:
        """members: [(apps, weights), ...]

        1. 사람마다 후보 전체에서의 순위 백분위 → 평균이 높은 상위 shortlist개만 남긴다 (보유 게임 제외)
        2. 남은 게임 안에서 사람마다 순위를 다시 매긴다 (0 = 이 중 제일 싫음, 1 = 제일 좋음)
        3. 점수 = 평균 순위 − λ·max(0, τ − 최저 순위). τ보다 낮게 본 사람이 있으면 감점
        2.4만 개 전체 백분위로는 알려진 게임이 누구에게나 0.98 이상이라 감점이 걸리지 않아서 2를 둔다.
        """
        S = np.stack([self.user_score(a, w, alpha) for a, w in members])
        R = S.argsort(1).argsort(1) / (S.shape[1] - 1)
        owned = set().union(*(a for a, _ in members))
        mean = np.where(self._not_owned(owned), R.mean(0), -np.inf)
        top = np.argsort(-mean, kind="stable")[:shortlist]

        r = S[:, top].argsort(1).argsort(1) / (len(top) - 1)
        s = r.mean(0) - lam * np.maximum(0, tau - r.min(0))
        return self.cand_ids[top[np.argsort(-s, kind="stable")[:k]]]
