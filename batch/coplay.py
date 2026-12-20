"""`coplay` ("같이 하는 게임") 통계를 만들고 색인에 넣는다 (README 3.4 기준값, 3.6, 계약 ③·⑦).

    python -X utf8 -m batch.coplay            # 계산 → data/clean/coplay/coplay.parquet → 색인 coplay-YYYYMMDD, 별칭 coplay
    python -X utf8 -m batch.coplay --no-index # 계산과 파일만

정의 (게임 A의 줄 하나 = 다른 게임 B):
- 학습용 사용자만 쓴다 (계약 ⑦, user_hash 앞 8자리). 검증·평가용을 넣으면 평가 점수가 부풀려진다
- "했다" = 플레이 시간이 공개된 사용자가 1시간 (60분) 이상 함
- sample = A를 한 사람 수, n_both = A와 B를 둘 다 한 사람 수
- pct = n_both / sample, base_pct = B를 한 사람 / 학습용 전체, lift = pct / base_pct (비율은 0~1)
- A: 한 사람이 20명 이상인 모든 게임. B: 추천 후보이고 A가 아닌 게임
- n_both 10명 이상, lift 1 초과 🔸. pct × log2(lift)가 큰 순서로 A마다 100개까지
"""

import argparse
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy import sparse

from collectors.common import ROOT, iso_utc

DATA = ROOT / "data"
OUT = DATA / "clean" / "coplay" / "coplay.parquet"
MIN_MINUTES = 60
MIN_SAMPLE = 20
MIN_BOTH = 10
TOP_N = 100
CHUNK = 400  # A 게임을 이만큼씩 나눠 곱한다 (메모리)


def split_of(user_hash):
    """계약 ⑦. reco/make_eval_set.py의 split_of와 같아야 한다 (시험에서 대조)."""
    n = int(user_hash[:8], 16) % 100
    return "test" if n < 10 else "valid" if n < 20 else "train"


def load_played():
    """학습용 사용자의 1시간 이상 플레이 (user_hash, app_id)와 학습용 전체 인원."""
    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
    own = own[own.playtime_known]
    users = own.user_hash.unique()
    train = {u for u in users if split_of(u) == "train"}
    own = own[own.user_hash.isin(train)]
    played = own.loc[own.playtime_forever >= MIN_MINUTES, ["user_hash", "app_id"]].drop_duplicates()
    return played, len(train)


class Prepared:
    """계산 준비물: 사용자 × 게임 행렬과 A·B 게임. Spark 작업 (batch/static_clean.py)이 이것을 나눠 보내
    A 묶음마다 rows()를 부른다. 게임 번호는 app_id 순으로 정렬해 어디서 돌려도 같은 결과가 나온다."""

    def __init__(self, user_codes, app_ids, n_users, candidates):
        app_ids = np.asarray(app_ids)
        self.g_index, g_codes = np.unique(app_ids, return_inverse=True)
        n_u = int(np.max(user_codes)) + 1 if len(user_codes) else 0
        self.x = sparse.csc_matrix((np.ones(len(app_ids), np.float32), (np.asarray(user_codes), g_codes)),
                                   shape=(n_u, len(self.g_index)))
        self.count = np.asarray(self.x.sum(axis=0)).ravel().astype(np.float64)  # 게임마다 한 사람 수
        self.a_cols = np.flatnonzero(self.count >= MIN_SAMPLE)
        cand = np.isin(self.g_index, np.asarray(list(candidates), dtype=self.g_index.dtype))
        b_cols = np.flatnonzero(cand & (self.count >= MIN_BOTH))
        self.xb = self.x[:, b_cols]
        self.base = self.count[b_cols] / n_users
        self.b_ids = self.g_index[b_cols]

    def chunks(self):
        return [self.a_cols[i:i + CHUNK] for i in range(0, len(self.a_cols), CHUNK)]

    def rows(self, cols):
        """A 게임 묶음 cols → 표 조각 (app_id 순, 같은 A 안에서는 점수 순)."""
        both = (self.x[:, cols].T @ self.xb).toarray().astype(np.float64)  # 둘 다 한 사람 수 (정수, 1,600만까지 정확)
        sample = self.count[cols][:, None]
        pct = both / sample
        lift = pct / self.base[None, :]
        keep = (both >= MIN_BOTH) & (lift > 1)
        a_ids = self.g_index[cols]
        keep &= a_ids[:, None] != self.b_ids[None, :]
        score = np.where(keep, pct * np.log2(np.where(keep, lift, 1)), -np.inf)
        parts = []
        for i in range(len(cols)):
            row = np.flatnonzero(keep[i])
            if not len(row):
                continue
            top = row[np.argsort(-score[i, row], kind="stable")[:TOP_N]]
            parts.append(pd.DataFrame({
                "app_id": int(a_ids[i]), "other_app_id": self.b_ids[top].astype(int),
                "pct": pct[i, top], "base_pct": self.base[top], "lift": lift[i, top],
                "n_both": both[i, top].astype(int), "sample": int(sample[i, 0])}))
        return typed(pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLS))


COLS = ["app_id", "other_app_id", "pct", "base_pct", "lift", "n_both", "sample"]


def typed(df):
    return df[COLS].astype({"app_id": "int32", "other_app_id": "int32", "pct": "float64", "base_pct": "float64",
                            "lift": "float64", "n_both": "int32", "sample": "int32"})


def compute(played, n_users, candidates):
    """played (user_hash, app_id) → coplay 표 (app_id, other_app_id, pct, base_pct, lift, n_both, sample)."""
    u_codes, _ = pd.factorize(played.user_hash)
    prep = Prepared(u_codes, played.app_id.to_numpy(), n_users, candidates)
    return pd.concat([prep.rows(c) for c in prep.chunks()], ignore_index=True)


def to_es(table, updated_at):
    for app_id, g in table.groupby("app_id", sort=False):
        yield {"app_id": int(app_id), "sample": int(g["sample"].iloc[0]), "updated_at": updated_at,
               "others": [{"app_id": int(r.other_app_id), "pct": round(float(r.pct), 4),
                           "base_pct": round(float(r.base_pct), 4), "lift": round(float(r.lift), 3),
                           "n_both": int(r.n_both)} for r in g.itertuples()]}


def load_index(table, now):
    from elasticsearch import helpers
    from batch.es import connect, mapping, swap_alias
    es = connect()
    index = f"coplay-{now:%Y%m%d}"
    if es.indices.exists(index=index):  # 같은 날 다시 만들면 새로 (전체 교체)
        es.indices.delete(index=index)
    body = mapping("coplay")
    es.indices.create(index=index, settings=body["settings"], mappings=body["mappings"])
    stamp = iso_utc(now)
    ok, errors = helpers.bulk(es.options(request_timeout=300),
                              ({"_index": index, "_id": d["app_id"], "_source": d} for d in to_es(table, stamp)),
                              chunk_size=500, raise_on_error=False)
    es.indices.refresh(index=index)
    if errors:
        print(f"실패 {len(errors)}건 → 별칭을 옮기지 않음")
        return 1
    swap_alias(es, "coplay", index)
    print(f"색인 {index}에 {ok}건, 별칭 coplay → {index}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-index", action="store_true")
    args = ap.parse_args(argv)
    now = datetime.now(timezone.utc)

    played, n_users = load_played()
    games = pd.read_parquet(DATA / "01_games/games.parquet", columns=["app_id", "is_candidate"])
    table = compute(played, n_users, games.loc[games.is_candidate, "app_id"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(OUT, index=False)
    print(f"학습용 사용자 {n_users:,}명, 게임 {table.app_id.nunique():,}개, {len(table):,}행 → {OUT.relative_to(ROOT)}")
    return 0 if args.no_index else load_index(table, now)


if __name__ == "__main__":
    sys.exit(main())
