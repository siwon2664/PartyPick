"""평가셋으로 추천 방식 비교 (NDCG@10, Hit@10).

    python -m reco.evaluate                  # 조정용(valid) 그룹
    python -m reco.evaluate --split test     # 최종 점수. 값을 다 정한 뒤 한 번만
    python -m reco.evaluate --llm 100        # 그룹 100개만 뽑아 점수+LLM까지 비교 (LLM 호출 비용 때문)
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from reco.methods import ALPHA, BETA, DATA, DELTA, GAMMA, Recommender
from reco.llm import Reranker

K = 10


def ndcg(rec, truth, k: int = K) -> float:
    dcg = sum(1 / np.log2(i + 2) for i, a in enumerate(rec[:k]) if a in truth)
    idcg = sum(1 / np.log2(i + 2) for i in range(min(len(truth), k)))
    return dcg / idcg


def member_inputs(members: set) -> dict:
    """사용자별 추천 입력 = 보유 게임에서 숨긴 게임을 뺀 것. weight = 게임 안 플탐 백분위."""
    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
    own = own[own.playtime_known]
    own["w"] = own.groupby("app_id").playtime_forever.rank(pct=True).where(own.playtime_forever > 0, 0.0)
    own = own[own.user_hash.isin(members)]
    held = pd.read_parquet(DATA / "eval/heldout.parquet")
    own = own.merge(held.assign(h=True), how="left", on=["user_hash", "app_id"])
    own = own[own.h.isna()]
    return {u: (d.app_id.to_numpy(), d.w.to_numpy()) for u, d in own.groupby("user_hash")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="valid", choices=["valid", "test"])
    ap.add_argument("--alpha", type=float, default=ALPHA)
    ap.add_argument("--beta", type=float, default=BETA, help="문서 벡터 가중치")
    ap.add_argument("--gamma", type=float, default=GAMMA, help="같이 하는 게임 가중치")
    ap.add_argument("--delta", type=float, default=DELTA, help="플레이 기록 SVD 가중치 (0 = SVD 넣기 전 방식)")
    ap.add_argument("--lam", type=float, default=1.0)
    ap.add_argument("--tau", type=float, default=0.5)
    ap.add_argument("--llm", type=int, default=0, help="이 수만큼 그룹을 뽑아 점수+LLM도 평가 (pick마다 절반)")
    a = ap.parse_args()

    groups = pd.read_parquet(DATA / "eval/groups.parquet").query("split == @a.split")
    if a.llm:
        groups = pd.concat(d.sample(min(a.llm // 2, len(d)), random_state=0) for _, d in groups.groupby("pick"))
    inputs = member_inputs(set().union(*groups.members.map(set)))
    rec = Recommender()

    reranker = Reranker() if a.llm else None

    def run(g):
        members = [inputs[u] for u in g.members]
        owned = set().union(*(m[0] for m in members))
        top20 = list(rec.party(members, a.alpha, a.lam, a.tau, k=20, beta=a.beta, gamma=a.gamma, delta=a.delta))
        outs = {"인기순": rec.popularity(owned), "점수": top20[:10]}
        if reranker:
            outs["점수+LLM 자유"] = [x for x, _ in reranker.rerank(members, top20, mode="free")]
            outs["점수+LLM 보수"] = [x for x, _ in reranker.rerank(members, top20, mode="keep")]
            # mode="reason"은 순서가 '점수'와 같아서 점수도 같다. 평가에서는 호출하지 않는다.
            outs["(점수 상위20 안 정답)"] = top20      # LLM이 아무리 잘 골라도 넘을 수 없는 Hit 상한
        return [{"pick": g.pick, "size": g.size, "method": name,
                 "ndcg": ndcg(list(out), set(g.truth)), "hit": bool(set(g.truth) & set(out))}
                for name, out in outs.items()]

    with ThreadPoolExecutor(16 if a.llm else 1) as ex:
        rows = [r for rs in ex.map(run, groups.itertuples()) for r in rs]

    r = pd.DataFrame(rows)
    print(f"split={a.split}  alpha={a.alpha} beta={a.beta} gamma={a.gamma} delta={a.delta} lam={a.lam} tau={a.tau}  그룹 {len(groups)}개\n")
    print(r.pivot_table(index="method", columns="pick", values=["ndcg", "hit"]).round(4))
    print()
    print(r.pivot_table(index=["pick", "size"], columns="method", values="ndcg").round(4))


if __name__ == "__main__":
    assert ndcg([1, 2, 3], {1}) == 1.0
    assert abs(ndcg([9, 1], {1}) - 1 / np.log2(3)) < 1e-12
    assert ndcg([9, 8], {1}) == 0.0
    main()
