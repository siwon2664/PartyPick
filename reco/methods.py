"""추천 방식: 인기순 기준선, 점수 방식(태그 취향 + 인기 → 개인 순위 → 파티 합산).

사용자 입력은 보유 게임 목록 (app_id, weight). weight = 그 게임 보유자 안에서의 플레이 시간 백분위(0~1),
안 해 본 게임은 0. 플탐 절대값 대신 백분위를 쓰는 이유: 게임마다 한 판 길이가 달라서.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

DATA = Path(__file__).resolve().parents[1] / "data"
ALPHA = 2.0     # 인기 가중치. valid(12/18 평가셋)에서 0.5~6 중 골랐다: 1.5보다 game·user 둘 다 좋고, 3 이상은 인기 게임 쪽으로 쏠림


class Recommender:
    def __init__(self, data: Path = DATA):
        games = pd.read_parquet(data / "01_games/games.parquet", columns=[
            "app_id", "is_candidate", "review_count", "name", "header_image", "tags_ko",
            "max_players", "korean", "is_free", "price_krw"])
        cand = games[games.is_candidate].reset_index(drop=True)
        self.meta = cand                                 # 응답·필터용 게임 정보 (행 순서 = cand_ids)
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

        # 게임별 플레이 시간 분포 (처음 온 사용자의 백분위 계산용). 게임마다 정렬된 구간으로 저장
        own = pd.read_parquet(data / "02_owned_internal/owned_games.parquet",
                              columns=["app_id", "playtime_forever", "playtime_known"])
        own = own[own.playtime_known].sort_values(["app_id", "playtime_forever"])
        self._pt = own.playtime_forever.to_numpy()
        pt_apps, starts = np.unique(own.app_id.to_numpy(), return_index=True)
        self._pt_span = dict(zip(pt_apps.tolist(), zip(starts, np.append(starts[1:], len(self._pt)))))

    def weights(self, apps, playtimes) -> np.ndarray:
        """보유 게임의 플레이 시간(분) → 그 게임 보유자 안에서의 백분위. 안 한 게임은 0.

        보유자 기록이 없는 게임을 해 봤으면 0.5 (중간)로 둔다.
        """
        out = np.zeros(len(apps))
        for i, (a, m) in enumerate(zip(apps, playtimes)):
            if m <= 0:
                continue
            span = self._pt_span.get(int(a))
            if span is None:
                out[i] = 0.5
            else:
                seg = self._pt[span[0]:span[1]]
                out[i] = np.searchsorted(seg, m, side="right") / len(seg)
        return out

    def allowed(self, players: int | None = None, korean: bool = False,
                max_price: int | None = None, free_only: bool = False,
                tags=(), exclude_tags=()) -> np.ndarray:
        """조건 필터 → 후보마다 True/False.

        인원: 최대 인원을 아는 게임(후보의 18%)만 거른다. 모르는 게임까지 빼면 후보가 너무 줄어든다.
        가격: 무료이거나 가격 ≤ max_price. 가격이 없는 유료 게임(판매 중지)은 뺀다.
        태그: 상점 상위 20개 태그(한국어)에 tags가 모두 있고 exclude_tags는 하나도 없어야 한다.
        """
        m = self.meta
        ok = np.ones(len(m), bool)
        if players:
            ok &= ~(m.max_players < players).fillna(False).to_numpy()
        if korean:
            ok &= m.korean.fillna(False).to_numpy(bool)
        free = m.is_free.fillna(False).to_numpy(bool)
        if free_only:
            ok &= free
        if max_price is not None:
            ok &= free | (m.price_krw <= max_price).fillna(False).to_numpy()
        if tags or exclude_tags:
            need, ban = set(tags), set(exclude_tags)
            ok &= np.array([t is not None and need <= set(t) and not ban & set(t) for t in m.tags_ko])
        return ok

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

    def solo_extras(self, apps, weights, ids, allowed=None, alpha=ALPHA, k=5):
        """개인 추천 화면용 → (ids 각각의 '상위 몇 %', 덜 해본 보유 게임 ids).

        상위 %: 조건 필터 전 전체 후보 중 내 점수 등수. 덜 해본: 보유 후보 중 그 게임 보유자 중앙값보다
        덜 한 게임(weight < 0.5)을 점수순으로. 1명이면 party() 순서가 이 점수 순서와 같다.
        """
        s = self.user_score(apps, weights, alpha)
        rank = (-s).argsort(kind="stable").argsort()        # 0 = 1등
        pos = pd.Series(np.arange(len(s)), index=self.cand_ids)
        pct = (rank[pos[list(ids)].to_numpy()] + 1) / len(s)

        less = np.isin(self.cand_ids, [a for a, w in zip(apps, weights) if w < 0.5])
        if allowed is not None:
            less &= allowed
        t = np.where(less, s, -np.inf)
        top = np.argsort(-t, kind="stable")[:k]
        return pct, self.cand_ids[top[np.isfinite(t[top])]]

    def party(self, members, alpha=ALPHA, lam=1.0, tau=0.5, k: int = 10, shortlist: int = 200,
              allowed: np.ndarray | None = None) -> np.ndarray:
        """members: [(apps, weights), ...], allowed: 조건 필터 결과 (None이면 전부 허용)

        1. 사람마다 후보 전체에서의 순위 백분위 → 평균이 높은 상위 shortlist개만 남긴다 (보유 게임 제외)
        2. 남은 게임 안에서 사람마다 순위를 다시 매긴다 (0 = 이 중 제일 싫음, 1 = 제일 좋음)
        3. 점수 = 평균 순위 − λ·max(0, τ − 최저 순위). τ보다 낮게 본 사람이 있으면 감점
        2.4만 개 전체 백분위로는 알려진 게임이 누구에게나 0.98 이상이라 감점이 걸리지 않아서 2를 둔다.
        """
        S = np.stack([self.user_score(a, w, alpha) for a, w in members])
        R = S.argsort(1).argsort(1) / (S.shape[1] - 1)
        owned = set().union(*(a for a, _ in members))
        ok = self._not_owned(owned) if allowed is None else self._not_owned(owned) & allowed
        mean = np.where(ok, R.mean(0), -np.inf)
        top = np.argsort(-mean, kind="stable")[:shortlist]
        top = top[np.isfinite(mean[top])]               # 조건에 맞는 게임이 shortlist보다 적을 때

        r = S[:, top].argsort(1).argsort(1) / max(len(top) - 1, 1)
        s = r.mean(0) - lam * np.maximum(0, tau - r.min(0))
        return self.cand_ids[top[np.argsort(-s, kind="stable")[:k]]]
