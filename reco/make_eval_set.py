"""평가셋 만들기: 가상 그룹과 정답(그룹원 모두가 좋아한 게임).

입력: data/02_owned_internal (스팀 보유 게임 = 서비스 입력과 같은 형태), data/01_games/games
출력: data/eval/heldout.parquet  (user_hash, app_id)  - 추천 입력에서 빼야 하는 '숨긴 게임'
      data/eval/groups.parquet   (group_id, pick, size, split, members, truth, seed_app_id)

절차
1. 좋아함 = 후보 게임 중 플레이 2시간 이상 + 그 게임 보유자 안에서 플레이 시간 상위 50%
   (플탐 절대값은 게임마다 길이가 달라서, 게임 안에서의 백분위로 본다)
2. 사용자마다 좋아한 게임의 20%를 숨긴다. 추천기는 나머지 보유 목록만 본다.
3. 게임 g를 고르고, g를 숨긴 채 좋아한 사람 중 k명을 뽑아 그룹을 만든다. g를 고르는 법은 두 가지:
   - pick="game": 게임 단위 균등 추첨. 비인기 게임이 많이 뽑혀 취향 반영력을 보기 좋다.
   - pick="user": 좋아한 사람 수에 비례해 추첨. 실제처럼 인기 게임이 많이 뽑힌다.
   둘 중 하나만 보면 인기순 기준선을 과소/과대평가하므로 두 결과를 같이 본다.
4. 정답 = 그룹원 모두가 '숨긴 채 좋아한' 게임 (g 포함).
5. 그룹을 pick·size마다 절반씩 split="tune"(λ·τ·가중치 조정용) / "test"(최종 점수, 마지막에 한 번만)로 나눈다.
   조정에 쓴 그룹으로 성능을 보고하면 점수가 부풀기 때문.
"""
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "eval"
SEED = 42
MIN_MINUTES = 120        # 좋아함 최소 플레이 시간 (분)
LIKE_PCT = 0.5           # 게임 안 플레이 시간 백분위 기준
HOLDOUT = 0.2            # 숨길 비율
MIN_LIKED = 10           # 이보다 적게 좋아한 사용자는 취향을 알기 어려워 제외
MAX_GAMES = 3000         # 게임 수만 개 가진 수집가 계정 제외
GROUPS_PER_SIZE = 200
SIZES = (2, 3, 4)


def liked_table() -> pd.DataFrame:
    users = pd.read_parquet(DATA / "02_owned_internal/users.parquet",
                            columns=["user_hash", "status", "game_count"])
    ok = users[(users.status == "ok") & (users.game_count <= MAX_GAMES)].user_hash
    cand = pd.read_parquet(DATA / "01_games/games.parquet",
                           columns=["app_id", "is_candidate"]).query("is_candidate").app_id

    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
    own = own[own.playtime_known & own.user_hash.isin(ok) & own.app_id.isin(cand)]
    own["pct"] = own.groupby("app_id").playtime_forever.rank(pct=True)
    liked = own[(own.playtime_forever >= MIN_MINUTES) & (own.pct >= LIKE_PCT)]
    n = liked.groupby("user_hash").app_id.transform("size")
    return liked.loc[n >= MIN_LIKED, ["user_hash", "app_id"]]


def make(liked: pd.DataFrame, rng: np.random.Generator):
    held = liked.groupby("user_hash", group_keys=False).sample(frac=HOLDOUT, random_state=SEED)
    by_game = held.groupby("app_id").user_hash.apply(list)
    by_user = held.groupby("user_hash").app_id.apply(set)

    rows = []
    for pick in ("game", "user"):
        for k in SIZES:
            n = by_game.str.len()
            games = n[n >= k]
            p = None if pick == "game" else (games / games.sum()).to_numpy()
            for _ in range(GROUPS_PER_SIZE):
                g = int(rng.choice(games.index.to_numpy(), p=p))
                members = tuple(sorted(rng.choice(by_game[g], size=k, replace=False)))
                truth = sorted(set.intersection(*(by_user[u] for u in members)))
                rows.append({"pick": pick, "size": k, "members": members, "truth": truth, "seed_app_id": g})
    groups = pd.DataFrame(rows).drop_duplicates(subset=["pick", "members"]).reset_index(drop=True)
    groups["members"] = groups.members.map(list)
    order = groups.groupby(["pick", "size"]).cumcount()     # 추첨 순서가 이미 무작위라 번갈아 나누면 된다
    groups.insert(3, "split", np.where(order % 2 == 0, "tune", "test"))
    groups.insert(0, "group_id", groups.index)
    return held, groups


def check(held: pd.DataFrame, groups: pd.DataFrame) -> None:
    held_pairs = set(zip(held.user_hash, held.app_id))
    for r in groups.itertuples():
        assert len(set(r.members)) == r.size
        assert r.seed_app_id in r.truth
        assert r.split in ("tune", "test")
        assert all((u, a) in held_pairs for u in r.members for a in r.truth)


if __name__ == "__main__":
    rng = np.random.default_rng(SEED)
    liked = liked_table()
    held, groups = make(liked, rng)
    check(held, groups)
    OUT.mkdir(exist_ok=True)
    held.to_parquet(OUT / "heldout.parquet", index=False)
    groups.to_parquet(OUT / "groups.parquet", index=False)

    print(f"좋아함 {len(liked):,}행 / 사용자 {liked.user_hash.nunique():,}명 / 게임 {liked.app_id.nunique():,}개",
          f"숨김 {len(held):,}행", sep="\n")
    print(groups.groupby(["pick", "size", "split"]).agg(그룹=("group_id", "size"),
                                     정답수_중앙값=("truth", lambda t: t.str.len().median()),
                                     게임종류=("seed_app_id", "nunique")))
