"""추천 방식: 인기순 기준선, 점수 방식(태그·문서 벡터·같이 하는 게임·인기·SVD → 개인 순위 → 파티 합산).

사용자 입력은 보유 게임 목록 (app_id, weight). weight = 그 게임 보유자 안에서의 플레이 시간 백분위(0~1),
안 해 본 게임은 0. 플탐 절대값 대신 백분위를 쓰는 이유: 게임마다 한 판 길이가 달라서.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

DATA = Path(__file__).resolve().parents[1] / "data"
ALPHA = 2.0     # 인기 가중치. valid(12/18 평가셋)에서 0.5~6 중 골랐다: 1.5보다 game·user 둘 다 좋고, 3 이상은 인기 게임 쪽으로 쏠림
BETA = 1.0      # 문서 벡터 가중치 (reco/embed.py). valid 12/21: 0.5와 전체 NDCG 차이 0.001, 2023년 이후 게임은 1이 더 좋음 (0.197→0.202). 2 이상은 떨어짐
GAMMA = 2.0     # "같이 하는 게임"(coplay) 가중치. valid 12/21: 0.5~8 중 2가 가장 좋음 (NDCG 0.184→0.322)
DELTA = 32.0    # 플레이 기록 SVD (reco/svd.py) 가중치의 최대값. valid 12/22: 24~64가 비슷하게 가장 좋음
DELTA_PER = 5   # 실제 가중치 = min(DELTA, 해 본 게임 수 / 5). 기록이 적으면 SVD가 오히려 점수를 떨어뜨린다
                # (valid에서 가장 좋은 값: 5개 2, 20개 4, 80개 8, 160개 이상 16)

COOP = {"협동", "온라인 협동", "로컬 협동", "협동 캠페인"}
VERSUS = {"PvP", "경쟁", "e스포츠", "배틀 로얄", "MOBA"}


def versus_main(tags, is_coop) -> bool:
    """협동 태그는 있지만 대전이 주된 게임인가 (CS2, Dota 2). 스팀 태그는 많이 붙은 순서라, 대전 태그가 협동·PvE보다
    앞이고 10위 안이거나, 대전 태그가 있는데 상점에 협동 기능 표시가 없으면 대전 게임으로 본다 (팀 포트리스 2)."""
    first = lambda names: next((i for i, t in enumerate(tags, 1) if t in names), 99)
    vs = first(VERSUS)
    return vs < 99 and (not is_coop or (vs <= 10 and vs < first(COOP | {"PvE"})))


class Recommender:
    def __init__(self, data: Path = DATA):
        games = pd.read_parquet(data / "01_games/games.parquet", columns=[
            "app_id", "is_candidate", "review_count", "name", "header_image", "tags_ko",
            "max_players", "max_online_coop", "max_offline_coop", "is_coop", "korean", "is_free", "price_krw",
            "percent_positive"])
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

        # 문서 벡터 (reco/embed.py) — 파일이 없으면 벡터 점수는 0
        self.vec = None
        emb = data / "cache/embed"
        if (emb / "vectors.npy").exists():
            v = np.load(emb / "vectors.npy")
            v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
            ids = pd.read_parquet(emb / "docs.parquet", columns=["app_id"]).app_id
            self.vrow = pd.Series(np.arange(len(ids)), index=ids.to_numpy())
            self.vec = v
            self.cand_vec = v[self.vrow[self.cand_ids].to_numpy()]   # 후보는 모두 문서가 있다 (embed.py 대상)

        # 같이 하는 게임: 보유 게임 A × 후보 B, 값 = pct·log2(lift) (학습용 사용자만).
        # Spark로 계산한 것 (reco/coplay_spark.py로 받음)을 쓰고, 없으면 pandas로 계산한 것 (batch/coplay.py). 두 규칙은 같다
        self.cop = None
        cp = data / "cache/coplay_spark.parquet"
        if not cp.exists():
            cp = data / "clean/coplay/coplay.parquet"
        if cp.exists():
            c = pd.read_parquet(cp, columns=["app_id", "other_app_id", "pct", "lift"])
            cpos = pd.Series(np.arange(len(self.cand_ids)), index=self.cand_ids)
            c = c[c.other_app_id.isin(cpos.index)]
            a_codes, a_ids = pd.factorize(c.app_id)
            self.crow = pd.Series(np.arange(len(a_ids)), index=a_ids)
            self.cop = sparse.csr_matrix((c.pct * np.log2(c.lift), (a_codes, cpos[c.other_app_id].to_numpy())),
                                         shape=(len(a_ids), len(self.cand_ids)))

        # 플레이 기록 SVD 게임 벡터 (reco/svd.py) — 파일이 없으면 SVD 점수는 0
        self.svd = None
        sp = data / "cache/svd/items.npz"
        if sp.exists():
            z = np.load(sp)
            self.svd = z["vectors"]
            self.srow = pd.Series(np.arange(len(self.svd)), index=z["app_ids"])
            r = self.srow.reindex(self.cand_ids)
            self.svd_seen = r.notna().to_numpy()         # 플레이 기록이 있는 후보 (나머지는 SVD 0점)
            self.cand_svd = np.zeros((len(r), self.svd.shape[1]), np.float32)
            self.cand_svd[self.svd_seen] = self.svd[r[self.svd_seen].astype(int)]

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

        인원: 최대 인원을 아는 게임(후보의 18%)만 거른다. 모르는 게임까지 빼면 후보가 너무 줄어든다 (대신 party(later=)로 뒤에 둔다).
              협동을 원하면 전체 인원 대신 협동 인원으로 본다 (Apex는 60명이지만 한 팀은 3명).
        가격: 무료이거나 가격 ≤ max_price. 가격이 없는 유료 게임(판매 중지)은 뺀다.
        태그: 상점 상위 20개 태그(한국어)에 tags가 모두 있고 exclude_tags는 하나도 없어야 한다.
        """
        m = self.meta
        ok = np.ones(len(m), bool)
        coop = bool(COOP & set(tags))
        if players:
            cap = m.max_players
            if coop:
                cap = m[["max_online_coop", "max_offline_coop"]].max(axis=1).fillna(cap)
            ok &= ~(cap < players).fillna(False).to_numpy(bool)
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
        if coop and not VERSUS & set(tags):
            ok &= ~np.array([t is not None and versus_main(t, c) for t, c in
                             zip(m.tags_ko, m.is_coop.fillna(False))])
        return ok

    def _not_owned(self, owned_apps) -> np.ndarray:
        return ~np.isin(self.cand_ids, list(owned_apps))

    def popularity(self, owned_apps, k: int = 10) -> np.ndarray:
        s = np.where(self._not_owned(owned_apps), self.pop, -np.inf)
        return self.cand_ids[np.argsort(-s, kind="stable")[:k]]

    def components(self, apps, weights):
        """사용자 하나의 후보별 점수 재료 (태그 코사인, 문서 벡터, 같이 하는 게임, SVD). 뒤의 셋은 0~1, 없으면 None."""
        weights = np.asarray(weights, np.float32)
        r = self.row.reindex(apps)
        ok = r.notna().to_numpy()
        profile = (sparse.csr_matrix(weights[ok]) @ self.tags[r[ok].astype(int)]).toarray().ravel()
        tag = self.cand_tags @ (profile / max(np.linalg.norm(profile), 1e-9))
        vec = cop = svd = None
        if self.vec is not None:
            r = self.vrow.reindex(apps)
            ok = r.notna().to_numpy()
            u = weights[ok] @ self.vec[r[ok].astype(int)]          # float32 유지 (2.4만×1536 행렬 복사 방지)
            vec = _unit(self.cand_vec @ u) if u.any() else np.zeros(len(tag), np.float32)
        if self.cop is not None:
            r = self.crow.reindex(apps)
            ok = r.notna().to_numpy()
            cop = _unit((sparse.csr_matrix(weights[ok]) @ self.cop[r[ok].astype(int)]).toarray().ravel())
        if self.svd is not None:
            r = self.srow.reindex(apps)
            ok = r.notna().to_numpy()
            u = weights[ok] @ self.svd[r[ok].astype(int)]
            svd = np.where(self.svd_seen, _unit(self.cand_svd @ u), 0)
        return tag, vec, cop, svd

    def user_score(self, apps, weights, alpha: float, beta: float = BETA, gamma: float = GAMMA,
                   delta: float = DELTA, parts=None) -> np.ndarray:
        """후보 게임마다 이 사용자와 맞는 정도 = 태그 코사인 + β·문서 벡터 + γ·같이 하는 게임 + δ·SVD + α·인기.
        δ는 해 본 게임이 적을수록 작아진다 (DELTA_PER).

        벡터, 같이 하는 게임, SVD는 사용자마다 0~1로 맞춘다 (벡터 코사인은 0.2~0.7에 몰려 있어 그대로 더하면 차이가 작다).
        parts: components() 결과를 미리 계산해 넘기면 다시 계산하지 않는다 (평가에서 가중치만 바꿀 때).
        """
        tag, vec, cop, svd = parts or self.components(apps, weights)
        s = tag + alpha * self.pop
        if beta and vec is not None:
            s = s + beta * vec
        if gamma and cop is not None:
            s = s + gamma * cop
        if delta and svd is not None:
            s = s + min(delta, np.count_nonzero(weights) / DELTA_PER) * svd
        return s

    def similar(self, app_id: int, k: int = 6) -> np.ndarray:
        """이 게임 하나만 좋아하는 사람의 점수로 고른 비슷한 게임. 인기는 약하게 본다."""
        s = self.user_score([app_id], [1.0], alpha=0.5)
        return self.cand_ids[np.argsort(-np.where(self._not_owned([app_id]), s, -np.inf), kind="stable")[:k]]

    def taste(self, members, k: int = 5) -> list[str]:
        """모두가 좋아하는 태그 k개. 사람마다 해 본 게임의 태그 비중을 구하고 가장 낮은 사람의 값이 높은 순."""
        rows = []
        for apps, w in members:
            own = dict(zip(np.asarray(apps).tolist(), w))
            t = {}
            for a, tags in self.meta.loc[self.meta.app_id.isin(own), ["app_id", "tags_ko"]].itertuples(index=False):
                for tag in list(tags)[:10] if tags is not None else []:
                    t[tag] = t.get(tag, 0) + own[a]
            if total := sum(t.values()):               # 비공개인 사람은 빼고 본다
                rows.append({tag: v / total for tag, v in t.items()})
        if not rows:
            return []
        common = set.intersection(*map(set, rows)) - {"싱글 플레이어", "멀티플레이어", "무료 플레이", "액션", "인디"}
        return sorted(common, key=lambda t: (-min(r[t] for r in rows), t))[:k]

    def solo_extras(self, apps, weights, ids, allowed=None, alpha=ALPHA, k=5, beta=BETA, gamma=GAMMA,
                    delta=DELTA):
        """개인 추천 화면용 → (ids 각각의 '상위 몇 %', 덜 해본 보유 게임 ids).

        상위 %: 조건 필터 전 전체 후보 중 내 점수 등수. 덜 해본: 보유 후보 중 그 게임 보유자 중앙값보다
        덜 한 게임(weight < 0.5)을 점수순으로. 1명이면 party() 순서가 이 점수 순서와 같다.
        """
        s = self.user_score(apps, weights, alpha, beta, gamma, delta)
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
              allowed: np.ndarray | None = None, beta=BETA, gamma=GAMMA, delta=DELTA,
              parts=None, later: np.ndarray | None = None) -> np.ndarray:
        """members: [(apps, weights), ...], allowed: 조건 필터 결과 (None이면 전부 허용)
        later: True인 게임은 점수와 상관없이 나머지 뒤에 둔다 (인원 조건이 있는데 최대 인원을 모르는 게임)

        1. 사람마다 후보 전체에서의 순위 백분위 → 평균이 높은 상위 shortlist개만 남긴다 (보유 게임 제외)
        2. 남은 게임 안에서 사람마다 순위를 다시 매긴다 (0 = 이 중 제일 싫음, 1 = 제일 좋음)
        3. 점수 = 평균 순위 − λ·max(0, τ − 최저 순위). τ보다 낮게 본 사람이 있으면 감점
        2.4만 개 전체 백분위로는 알려진 게임이 누구에게나 0.98 이상이라 감점이 걸리지 않아서 2를 둔다.
        """
        parts = parts or [None] * len(members)
        S = np.stack([self.user_score(a, w, alpha, beta, gamma, delta, p) for (a, w), p in zip(members, parts)])
        R = S.argsort(1).argsort(1) / (S.shape[1] - 1)
        owned = set().union(*(a for a, _ in members))
        ok = self._not_owned(owned) if allowed is None else self._not_owned(owned) & allowed
        mean = np.where(ok, R.mean(0), -np.inf)
        later = np.zeros(len(mean), bool) if later is None else later
        top = np.lexsort((-mean, later, ~ok))[:shortlist]         # 조건에 안 맞는 게임은 맨 뒤
        top = top[np.isfinite(mean[top])]               # 조건에 맞는 게임이 shortlist보다 적을 때

        r = S[:, top].argsort(1).argsort(1) / max(len(top) - 1, 1)
        s = r.mean(0) - lam * np.maximum(0, tau - r.min(0))
        return self.cand_ids[top[np.lexsort((-s, later[top]))[:k]]]


def _unit(x: np.ndarray) -> np.ndarray:
    """0~1로 맞춤 (최소 0, 최대 1). 모두 같으면 0."""
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)
