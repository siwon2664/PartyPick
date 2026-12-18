"""평가셋 만들기: 가상 그룹과 정답(그룹원 모두가 좋아한 게임). 기준은 README 4.8 계약 ⑦.

입력: data/02_owned_internal, data/01_games (팀 공유 데이터 압축을 data/에 푼 것)
출력: data/eval/heldout.parquet  (user_hash, app_id, split)  - 추천 입력에서 빼야 하는 '숨긴 게임'
      data/eval/groups.parquet   (group_id, pick, size, split, members, truth, seed_app_id)

절차
1. 사용자를 해시로 나눈다: 평가용(test) 10%, 검증용(valid) 10%, 나머지는 학습용(train).
   "같이 하는 게임" 통계와 실험 학습은 학습용만 쓴다. 그래서 정답은 검증용과 평가용에서만 숨긴다.
   학습용에서 숨기면 통계에 정답이 이미 들어 있어 점수가 부풀기 때문.
2. 좋아함 = 2시간 이상 했고, 플레이 시간이 그 게임의 중앙값 이상 (README 3.4).
   중앙값은 학습용 사용자가 2시간 이상 한 기록으로 구한다. 그런 사람이 20명보다 적으면 2시간 이상만 본다.
   (README 3.4의 1시간에서 2시간으로 올림, 12/18 김시원)
3. 좋아한 추천 후보가 5개 이상인 사용자마다 약 20%를 해시로 골라 숨긴다. 추천기는 나머지 보유 목록만 본다.
4. 게임 g를 고르고, g를 숨긴 사람 중 k명을 뽑아 그룹을 만든다. g를 고르는 법은 두 가지:
   - pick="game": 게임 단위 균등 추첨. 비인기 게임이 많이 뽑혀 취향 반영력을 보기 좋다.
   - pick="user": 숨긴 사람 수에 비례해 추첨. 실제처럼 인기 게임이 많이 뽑힌다.
   둘 중 하나만 보면 인기순 기준선을 과소/과대평가하므로 두 결과를 같이 본다.
5. 정답 = 그룹원 모두가 숨긴 게임 (g 포함).
6. 검증용 그룹은 λ·τ·가중치 조정에, 평가용 그룹은 최종 점수에 마지막에 한 번만 쓴다.
"""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "eval"
SEED = 42
MIN_MINUTES = 120        # 좋아함 최소 플레이 시간 (분)
MIN_PLAYERS = 20         # 중앙값을 믿을 수 있는 최소 인원
FALLBACK_MINUTES = 120   # 인원이 모자란 게임의 기준 (분)
MIN_LIKED = 5            # 이보다 적게 좋아한 사용자는 정답을 만들지 않음
GROUPS_PER_SIZE = 100    # pick·size·split마다
SIZES = range(2, 9)      # 서비스와 같은 2~8명


def split_of(user_hash: str) -> str:
    n = int(user_hash[:8], 16) % 100
    return "test" if n < 10 else "valid" if n < 20 else "train"


def is_hidden(user_hash: str, app_id: int) -> bool:
    return int(hashlib.sha256(f"{user_hash}:{app_id}".encode()).hexdigest()[:8], 16) % 5 == 0


def liked_table() -> pd.DataFrame:
    """검증용·평가용 사용자가 좋아한 추천 후보 (user_hash, app_id, split)."""
    games = pd.read_parquet(DATA / "01_games/games.parquet", columns=["app_id", "is_candidate"])
    cand = games[games.is_candidate].app_id
    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["user_hash", "app_id", "playtime_forever", "playtime_known"])
    own = own[own.playtime_known & own.app_id.isin(cand) & (own.playtime_forever >= MIN_MINUTES)]
    own["split"] = own.user_hash.map({u: split_of(u) for u in own.user_hash.unique()})

    stat = own[own.split == "train"].groupby("app_id").playtime_forever.agg(["median", "size"])
    need = own.app_id.map(stat["median"].where(stat["size"] >= MIN_PLAYERS)).fillna(FALLBACK_MINUTES)
    return own.loc[(own.playtime_forever >= need) & (own.split != "train"), ["user_hash", "app_id", "split"]]


def hide(liked: pd.DataFrame) -> pd.DataFrame:
    n = liked.groupby("user_hash").app_id.transform("size")
    liked = liked[n >= MIN_LIKED]
    held = liked[[is_hidden(u, a) for u, a in zip(liked.user_hash, liked.app_id)]]
    return held.sort_values(["user_hash", "app_id"], ignore_index=True)     # 입력 순서가 달라도 같은 결과


def make_groups(held: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    by_user = held.groupby("user_hash").app_id.apply(set)
    rows = []
    for split in ("valid", "test"):
        by_game = held[held.split == split].groupby("app_id").user_hash.apply(list)
        n = by_game.str.len()
        for pick in ("game", "user"):
            for k in SIZES:
                games = n[n >= k]
                p = None if pick == "game" else (games / games.sum()).to_numpy()
                for _ in range(GROUPS_PER_SIZE):
                    g = int(rng.choice(games.index.to_numpy(), p=p))
                    members = tuple(sorted(rng.choice(by_game[g], size=k, replace=False)))
                    truth = sorted(set.intersection(*(by_user[u] for u in members)))
                    rows.append({"pick": pick, "size": k, "split": split, "members": members,
                                 "truth": truth, "seed_app_id": g})
    groups = pd.DataFrame(rows).drop_duplicates(subset=["pick", "members"]).reset_index(drop=True)
    groups["members"] = groups.members.map(list)
    groups.insert(0, "group_id", groups.index)
    return groups


def check(held: pd.DataFrame, groups: pd.DataFrame) -> None:
    assert set(held.split) == {"valid", "test"}
    held_pairs = set(zip(held.user_hash, held.app_id))
    for r in groups.itertuples():
        assert len(set(r.members)) == r.size
        assert r.seed_app_id in r.truth
        assert all(split_of(u) == r.split for u in r.members)
        assert all((u, a) in held_pairs for u in r.members for a in r.truth)


if __name__ == "__main__":
    held = hide(liked_table())
    groups = make_groups(held, np.random.default_rng(SEED))
    check(held, groups)
    OUT.mkdir(exist_ok=True)
    held.to_parquet(OUT / "heldout.parquet", index=False)
    groups.to_parquet(OUT / "groups.parquet", index=False)

    print(held.groupby("split").agg(사용자=("user_hash", "nunique"), 정답=("app_id", "size"), 게임=("app_id", "nunique")))
    print(groups.groupby(["split", "pick", "size"]).agg(그룹=("group_id", "size"),
                                     정답수_중앙값=("truth", lambda t: t.str.len().median()),
                                     게임종류=("seed_app_id", "nunique")).to_string())
