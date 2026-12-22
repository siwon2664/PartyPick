"""플레이 기록 SVD → 게임 벡터. 추천 점수의 SVD 재료 (reco/methods.py의 DELTA).

    python -X utf8 -m reco.svd      # → data/cache/svd/items.npz (app_ids, vectors). 몇 초

학습용 사용자만 쓴다 (README 4.8 계약 ⑦). 사용자 × 게임 행렬의 값 = 그 게임 보유자 안의 플레이 시간 백분위.
owned_games를 새로 받으면 다시 돌린다. HGB까지 쓴 실험과 비율 찾기는 reco/svd_hgb.py.
"""
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.decomposition import TruncatedSVD

from reco.make_eval_set import split_of
from reco.methods import DATA

DIM = 64        # valid에서 32·64·128·256 중 가장 좋음
OUT = DATA / "cache/svd/items.npz"


def main():
    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
    own = own[own.playtime_known]
    own["w"] = own.groupby("app_id").playtime_forever.rank(pct=True)
    own = own[(own.playtime_forever > 0) & (own.user_hash.map({u: split_of(u) for u in own.user_hash.unique()}) == "train")]
    u, users = pd.factorize(own.user_hash)
    g, apps = pd.factorize(own.app_id)
    m = sparse.csr_matrix((own.w.to_numpy(np.float32), (u, g)))
    v = TruncatedSVD(DIM, random_state=42).fit(m).components_.T.astype(np.float32)
    assert np.isfinite(v).all() and v.shape == (len(apps), DIM)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez(OUT, app_ids=np.asarray(apps, np.int64), vectors=v)
    print(f"학습용 사용자 {len(users):,}명, 게임 {len(apps):,}개 → {OUT}")


if __name__ == "__main__":
    main()
