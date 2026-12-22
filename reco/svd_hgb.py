"""실험: SVD + HGB로 학습한 순위가 지금 점수 방식보다 나은지 비교 (README 4.8).

    python -X utf8 -m reco.svd_hgb                 # valid에서 설정 비교
    python -X utf8 -m reco.svd_hgb --split test    # 고른 설정(BEST)으로 한 번만
    python -X utf8 -m reco.svd_hgb --blend         # 지금 점수 + δ·SVD의 비율을 valid에서 찾기 (HGB 없음)
    python -X utf8 -m reco.svd_hgb --blend --split test   # 고른 비율(BLEND)로 한 번만

학습 (학습용 사용자만)
1. 학습용 사용자를 80:20으로 나눈다. 80%의 사용자 × 게임 플레이 백분위 행렬로 SVD → 게임 벡터.
2. 나머지 20%는 평가셋과 같은 규칙으로 좋아한 게임을 숨기고, HGB가 숨긴 게임(1)과 안 가진 게임(0)을 가른다.
   둘을 나누는 이유: SVD가 이미 본 플레이 기록을 HGB의 정답으로 쓰면 SVD 점수를 실제보다 믿게 된다.
특징: SVD 유사도(내적·코사인), 태그 유사도, 리뷰 수, 긍정 비율.
결과 (12/22): SVD는 서비스에 넣었고 (reco/svd.py, DELTA) HGB는 SVD만 쓴 것과 비슷해서 뺐다.
여기서 "지금 방식"은 SVD를 넣기 전 점수 (δ = 0).
파티 합산(λ, τ)과 보유 게임 제외는 점수 방식의 Recommender.party를 그대로 쓴다.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import HistGradientBoostingClassifier

from reco.evaluate import member_inputs, ndcg
from reco.make_eval_set import FALLBACK_MINUTES, MIN_LIKED, MIN_MINUTES, MIN_PLAYERS, is_hidden, split_of
from reco.methods import ALPHA, BETA, DATA, DELTA, GAMMA, Recommender, _unit

SEED = 42
N_NEG = 50          # 정답 하나당 안 가진 게임 수
BEST = {"dim": 64, "scale": 0.0, "neg": "pop", "leaves": 15}     # valid에서 SVD + HGB NDCG@10이 가장 높은 설정

BLEND = (ALPHA, BETA, GAMMA, DELTA)     # 서비스는 δ를 게임 수에 따라 줄인다 (methods.DELTA_PER). α, β, γ, δ(SVD). valid에서 δ는 24~64가 비슷하고 α·β·γ는 바꿔도 이득이 0.001 이하


class Learned(Recommender):
    def __init__(self):
        super().__init__()
        g = pd.read_parquet(DATA / "01_games/games.parquet",
                            columns=["app_id", "is_candidate", "percent_positive", "release_date"])
        g = g[g.is_candidate].reset_index(drop=True)
        assert (g.app_id.to_numpy() == self.cand_ids).all()
        self.positive = g.percent_positive.to_numpy(np.float32)
        self.recent = set(g.app_id[g.release_date >= "2023-01-01"])

        own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                              columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
        own = own[own.playtime_known]
        own["w"] = own.groupby("app_id").playtime_forever.rank(pct=True).where(own.playtime_forever > 0, 0.0)
        own = own[own.user_hash.map({u: split_of(u) for u in own.user_hash.unique()}) == "train"]
        # split_of는 앞 8자리를 쓰므로 그다음 자리로 나눈다
        hgb = own.user_hash.map({u: int(u[8:16], 16) % 5 == 0 for u in own.user_hash.unique()})
        self.all_own = own
        self.svd_own, self.hgb_own = own[~hgb], own[hgb]
        self.train_users = self._train_users(own)

    def _train_users(self, own):
        """HGB용 사용자마다 (남은 보유 게임, 가중치, 숨긴 게임 위치, 보유 게임 전체). 규칙은 make_eval_set과 같다."""
        liked = own[own.app_id.isin(self.cand_ids) & (own.playtime_forever >= MIN_MINUTES)]
        stat = liked.groupby("app_id").playtime_forever.agg(["median", "size"])
        need = stat["median"].where(stat["size"] >= MIN_PLAYERS).fillna(FALLBACK_MINUTES)
        pos = pd.Series(np.arange(len(self.cand_ids)), index=self.cand_ids)
        out = []
        for u, d in self.hgb_own.groupby("user_hash"):
            apps, w, t = d.app_id.to_numpy(), d.w.to_numpy(), d.playtime_forever.to_numpy()
            like = (t >= MIN_MINUTES) & (t >= need.reindex(apps).fillna(np.inf).to_numpy())
            if like.sum() < MIN_LIKED:
                continue
            hid = np.array([l and is_hidden(u, a) for l, a in zip(like, apps)])
            if hid.any():
                out.append((apps[~hid], w[~hid], pos[apps[hid]].to_numpy(), apps))
        return out

    def fit_svd(self, dim, scale):
        """scale: 게임 열을 (플레이한 사람 수)^scale로 나눔. 클수록 인기 게임의 영향이 준다."""
        o = self.svd_own[self.svd_own.w > 0]
        u, _ = pd.factorize(o.user_hash)
        g, apps = pd.factorize(o.app_id)
        m = sparse.csr_matrix((o.w.to_numpy(np.float32), (u, g)))
        m = m @ sparse.diags((1 / np.bincount(g) ** scale).astype(np.float32))
        v = TruncatedSVD(dim, random_state=SEED).fit(m).components_.T.astype(np.float32)
        self.srow = pd.Series(np.arange(len(apps)), index=apps)
        self.item = np.vstack([v, np.zeros((1, dim), np.float32)])          # 마지막 줄 = 기록 없는 게임
        r = self.srow.reindex(self.cand_ids).fillna(len(apps)).astype(int).to_numpy()
        self.cand_item = self.item[r]
        self.cand_norm = np.maximum(np.linalg.norm(self.cand_item, axis=1), 1e-9)
        self.unseen = r == len(apps)

    def features(self, apps, weights):
        """후보 전체 × 특징. 기록이 없는 게임의 SVD 값은 NaN (HGB가 '모름'으로 따로 다룬다)."""
        weights = np.asarray(weights, np.float32)
        r = self.srow.reindex(apps)
        ok = r.notna().to_numpy()
        u = weights[ok] @ self.item[r[ok].astype(int)]
        dot = self.cand_item @ (u / max(np.linalg.norm(u), 1e-9))
        cos = dot / self.cand_norm
        r = self.row.reindex(apps)
        ok = r.notna().to_numpy()
        p = (sparse.csr_matrix(weights[ok]) @ self.tags[r[ok].astype(int)]).toarray().ravel()
        tag = self.cand_tags @ (p / max(np.linalg.norm(p), 1e-9))
        dot, cos = _unit(dot), _unit(cos)
        dot[self.unseen] = cos[self.unseen] = np.nan
        return np.column_stack([dot, cos, _unit(tag), self.pop, self.positive]).astype(np.float32)

    def fit_hgb(self, neg, leaves):
        rng = np.random.default_rng(SEED)
        p = self.pop / self.pop.sum()
        X, y = [], []
        for apps, w, hid, owned in self.train_users:
            f = self.features(apps, w)
            n = N_NEG * len(hid)
            j = rng.choice(len(p), n) if neg == "uniform" else rng.choice(len(p), n, p=p)
            j = j[~np.isin(self.cand_ids[j], owned)]
            X += [f[hid], f[j]]
            y += [np.ones(len(hid)), np.zeros(len(j))]
        X, y = np.vstack(X), np.concatenate(y)
        self.hgb = HistGradientBoostingClassifier(max_leaf_nodes=leaves, learning_rate=0.05, max_iter=300,
                                                  l2_regularization=1.0, early_stopping=True, random_state=SEED)
        self.hgb.fit(X, y)
        return int(y.sum()), len(y), self.hgb.n_iter_

    def scores(self, apps, weights):
        """→ (SVD만, SVD + HGB). HGB는 같은 값이 많이 나와서 SVD 점수로 동점을 가른다."""
        f = self.features(apps, weights)
        svd = np.nan_to_num(f[:, 0])
        return svd, self.hgb.decision_function(f) + 1e-6 * svd

    def user_score(self, apps, weights, alpha, beta=BETA, gamma=GAMMA, delta=DELTA, parts=None):
        """parts가 배열이면 미리 계산한 점수로 본다 → party()를 그대로 쓸 수 있다."""
        return parts if isinstance(parts, np.ndarray) else super().user_score(apps, weights, alpha, beta, gamma, delta, parts)


def evaluate(rec, groups, inputs, base=True):
    """그룹마다 방식별 NDCG@10·Hit@10·Recall@50·2023년 이후 NDCG@10."""
    cache = {u: rec.scores(*inputs[u]) for u in inputs}
    rows = []
    for g in groups.itertuples():
        members = [inputs[u] for u in g.members]
        outs = {}
        if base:
            outs["인기순"] = rec.popularity(set().union(*(m[0] for m in members)), k=50)
            outs["점수 (지금 방식)"] = rec.party(members, k=50, delta=0)
        for i, name in enumerate(["SVD만", "SVD + HGB"]):
            outs[name] = rec.party(members, k=50, parts=[cache[u][i] for u in g.members])
        truth = set(g.truth)
        new = truth & rec.recent
        for name, out in outs.items():
            out = list(out)
            rows.append({"group": g.group_id, "pick": g.pick, "size": g.size, "method": name,
                         "ndcg10": ndcg(out, truth), "hit10": bool(truth & set(out[:10])),
                         "recall50": len(truth & set(out)) / len(truth),
                         "ndcg10_2023+": ndcg(out, new) if new else np.nan})
    return pd.DataFrame(rows)


def diff_ci(d, name):
    """같은 그룹끼리 NDCG@10 차이를 그룹 단위로 다시 뽑아 95% 구간."""
    b = np.random.default_rng(SEED).choice(d, (5000, len(d))).mean(1)
    print(f"NDCG@10 차이 ({name}): {d.mean():+.4f}, 95% 구간 {np.percentile(b, 2.5):+.4f} ~ {np.percentile(b, 97.5):+.4f}")


def blend(rec, groups, inputs, search):
    """점수 = 태그 + α·인기 + β·문서 벡터 + γ·같이 하는 게임 + δ·SVD. δ부터 찾고 나머지를 하나씩 다시 맞춘다."""
    rec.svd_own = rec.all_own                   # HGB를 안 쓰므로 학습용 사용자 전부로 SVD를 만든다
    rec.fit_svd(BEST["dim"], BEST["scale"])
    parts = {}
    for u, (a, w) in inputs.items():
        f = rec.features(a, w)
        tag, vec, cop, _ = rec.components(a, w)
        parts[u] = np.stack([tag, rec.pop, vec, cop, np.nan_to_num(f[:, 0])]).astype(np.float32)

    def run(c):
        coef = np.array([1, *c], np.float32)
        s = {u: coef @ p for u, p in parts.items()}

        def one(g):
            out = list(rec.party([inputs[u] for u in g.members], k=50, parts=[s[u] for u in g.members]))
            truth, new = set(g.truth), set(g.truth) & rec.recent
            return {"pick": g.pick, "ndcg10": ndcg(out, truth), "hit10": bool(truth & set(out[:10])),
                    "recall50": len(truth & set(out)) / len(truth), "ndcg10_2023+": ndcg(out, new) if new else np.nan,
                    "기록 없는 게임": np.isin(out[:10], rec.cand_ids[rec.unseen]).mean()}
        with ThreadPoolExecutor(6) as ex:
            r = pd.DataFrame(ex.map(one, groups.itertuples()))
        per_group[c] = r.ndcg10.to_numpy()
        m = r.drop(columns="pick").mean()
        by = r.groupby("pick").ndcg10.mean()
        print("α={:g} β={:g} γ={:g} δ={:g}".format(*c).ljust(28),
              " ".join(f"{k} {v:.4f}" for k, v in m.items()), f"| game {by['game']:.4f} user {by['user']:.4f}", flush=True)
        return m["ndcg10"]

    per_group, seen = {}, {}
    def score(c):
        if c not in seen:
            seen[c] = run(c)
        return seen[c]

    best = (ALPHA, BETA, GAMMA, 0.0)
    score(best)
    if not search:
        score(BLEND)
        diff_ci(per_group[BLEND] - per_group[best], "지금 점수 + SVD − 지금 점수")
        return
    grids = [(0, .25, .5, 1, 2, 3, 4), (0, .5, 1, 2), (0, .5, 1, 2, 4), (1, 2, 4, 8, 16, 32)]
    for i in (3, 0, 2, 1, 3, 0):
        best = max([best[:i] + (float(x),) + best[i + 1:] for x in grids[i]] + [best], key=score)
        print("→ 지금까지 가장 좋음", best, flush=True)


METRICS = ["ndcg10", "hit10", "recall50", "ndcg10_2023+"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="valid", choices=["valid", "test"])
    ap.add_argument("--blend", action="store_true")
    a = ap.parse_args()
    pd.set_option("display.width", 200)
    groups = pd.read_parquet(DATA / "eval/groups.parquet").query("split == @a.split")
    inputs = member_inputs(set().union(*groups.members.map(set)))
    rec = Learned()
    if a.blend:
        return blend(rec, groups, inputs, search=a.split == "valid")     # 비율은 valid에서만 찾는다

    if a.split == "valid":
        grid = [dict(BEST, **c) for c in (
            {}, {"dim": 32}, {"dim": 128}, {"dim": 256}, {"scale": 0.5}, {"scale": 0.5, "dim": 128},
            {"neg": "pop"}, {"leaves": 7}, {"leaves": 31})]
    else:
        grid = [BEST]
    for i, c in enumerate(grid):
        rec.fit_svd(c["dim"], c["scale"])
        n_pos, n, it = rec.fit_hgb(c["neg"], c["leaves"])
        r = evaluate(rec, groups, inputs, base=i == 0)
        print(f"\n{c}  학습 {n:,}줄 (정답 {n_pos:,}), 나무 {it}그루", flush=True)
        print(r.groupby("method")[METRICS].mean().round(4), flush=True)
    if a.split == "test":
        print(r.pivot_table(index="method", columns="pick", values=METRICS).round(4).to_string())
        print(r.pivot_table(index=["pick", "size"], columns="method", values="ndcg10").round(4).to_string())
        w = r.pivot(index="group", columns="method", values="ndcg10")
        diff_ci((w["SVD + HGB"] - w["점수 (지금 방식)"]).to_numpy(), "SVD + HGB − 점수")


if __name__ == "__main__":
    main()
