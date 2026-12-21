"""스팀 동접 수집기: 추천 후보 게임의 지금 동접을 단계별 주기로 받아 파일에 쌓는다 (README 3.1, B 인수인계 3번).

한 줄 = 계약 ① `player-counts` 메시지 {app_id, player_count, polled_at} (README 3.3).
    data/live/player_counts/dt=YYYY-MM-DD/hour=HH.jsonl  (한국 날짜·시)
    data/live/collection_log.jsonl  (source = player_counts/top50 · next500 · next450 · rest)

| 단계    | 게임                    | 주기                     |
| top50   | 동접 순위 1~50위        | 5분                      |
| next500 | 51~550위                | 20분 (12/21 1시간에서 줄임) |
| next450 | 551~1000위 (12/21 더함) | 1시간                    |
| rest    | 나머지 후보 (약 2.3만)  | 매일 05:00 KST (Spark 06:00 전) |

12/21: 급상승 후보 (동접 300명 이상, 약 1,000개)가 51~1000위에 있어 동접이 1시간~하루에 한 번만 바뀌었다.
하루 호출 약 5만 → 약 8.4만 (top50 1.44만 + next500 3.6만 + next450 1.08만 + rest 2.3만). 스팀 하루 한도 10만 안.

순위는 실제 동접으로 매긴다. Kaggle `peak_ccu`는 신작이 0이라 (PEAK가 5,195위) 처음 켤 때 후보 전체를
한 번 받아 순위를 만들고 `data/live/player_counts_rank.json`에 둔다. 매일 rest를 받은 뒤 다시 매긴다.

키는 보내지 않는다 (`GetNumberOfCurrentPlayers`는 키가 필요 없다). 없는 게임은 result=42 → player_count null.

    python -X utf8 -m collectors.player_counts                 # 계속 돈다
    python -X utf8 -m collectors.player_counts --once top50    # 지금 한 단계만
"""

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from collectors import common
from collectors.common import (LIVE, ROOT, UTC, FetchError, iso_utc, log, loop, request_json, run_forever,
                               safe_error, setup_logging, single_instance, to_int)

URL = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/"
RAW = "player_counts"
TIERS = {  # 이름: (순위 시작, 끝, 주기 초, 시각 밀기 초)
    "top50": (0, 50, 300, 0),
    "next500": (50, 550, 1200, 0),
    "next450": (550, 1000, 3600, 0),
    "rest": (1000, None, 86400, 72000),  # 20:00 UTC = 05:00 KST
}
WORKERS = 8
RANK_FILE = "player_counts_rank.json"


def message(app_id, player_count, polled_at):
    return {"app_id": int(app_id), "player_count": to_int(player_count), "polled_at": polled_at}


def parse(app_id, js, polled_at):
    """{"response": {"player_count": 8759, "result": 1}} → 한 줄. result가 1이 아니면 player_count null."""
    resp = (js or {}).get("response") or {}
    count = resp.get("player_count") if resp.get("result") == 1 else None
    return message(app_id, count, polled_at)


def load_candidates(path=None):
    """추천 후보 app_id와 처음 순위 (peak_ccu, review_count 순). 공유 데이터 01_games/games."""
    import pandas as pd
    g = pd.read_parquet(path or ROOT / "data/01_games/games.parquet",
                        columns=["app_id", "is_candidate", "peak_ccu", "review_count"])
    c = g[g.is_candidate].sort_values(["peak_ccu", "review_count"], ascending=False, na_position="last")
    return [int(a) for a in c.app_id]


class Ranking:
    """후보를 최근 동접 순으로 줄 세운다. 동접을 모르는 게임은 처음 순위 그대로 뒤에 둔다."""

    def __init__(self, candidates, path=None):
        self.candidates = candidates
        self.path = path or LIVE / RANK_FILE
        self.lock = threading.Lock()
        self.counts, self.order, self.updated_at = {}, list(candidates), None
        if self.path.exists():
            saved = json.loads(self.path.read_text("utf-8"))
            self.counts = {int(k): v for k, v in saved.get("counts", {}).items()}
            self.updated_at = saved.get("updated_at")
            self.rerank()

    @property
    def ready(self):
        """실제 동접으로 매긴 순위가 있는가 (없으면 처음 켤 때 전체를 한 번 받는다)."""
        return self.updated_at is not None

    def tier(self, name):
        start, end = TIERS[name][:2]
        with self.lock:
            return self.order[start:end]

    def record(self, rows):
        with self.lock:
            for r in rows:
                self.counts[r["app_id"]] = r["player_count"]

    def rerank(self):
        first = {a: i for i, a in enumerate(self.candidates)}
        with self.lock:
            self.order = sorted(self.candidates, key=lambda a: (
                -(self.counts.get(a) if self.counts.get(a) is not None else -1), first[a]))

    def save(self, now):
        self.rerank()
        with self.lock:
            self.updated_at = iso_utc(now)
            data = {"updated_at": self.updated_at, "counts": {str(k): v for k, v in self.counts.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), "utf-8")
        tmp.replace(self.path)
        log.info("동접 순위 다시 매김: 1위 %s, 50위 %s", self.order[0], self.order[49] if len(self.order) > 49 else None)


class Fetcher:
    def __init__(self, workers=WORKERS):
        self.local = threading.local()
        self.workers = workers

    def _session(self):
        if not hasattr(self.local, "s"):
            self.local.s = requests.Session()
        return self.local.s

    def one(self, app_id, polled_at):
        try:
            js = request_json(self._session(), "GET", URL, params={"appid": app_id})
        except FetchError as e:
            if getattr(e, "status", None) == 404:  # 동접 정보가 없는 앱 (추가 콘텐츠 등). result=42처럼 null
                return message(app_id, None, polled_at)
            raise
        return parse(app_id, js, polled_at)

    def fetch(self, app_ids, polled_at, rows):
        """여러 게임을 동시에 받는다. 실패한 게임은 줄을 쓰지 않고 (모르는 값) 끝에 partial로 알린다."""
        failed = []

        def job(a):
            try:
                return self.one(a, polled_at)
            except Exception as e:
                failed.append(safe_error(e))
                return None

        with ThreadPoolExecutor(self.workers) as ex:
            rows += [r for r in ex.map(job, app_ids) if r is not None]
        if failed:
            kinds = sorted(set(failed))
            raise FetchError(f"{len(failed)}개 실패 ({', '.join(kinds[:3])})")


def run_tier(name, polled_at, ranking, fetcher, app_ids=None):
    ids = ranking.tier(name) if app_ids is None else app_ids
    status, rows = common.run_cycle(f"{RAW}/{name}", polled_at,
                                    lambda stamp, out: fetcher.fetch(ids, stamp, out), raw_source=RAW)
    ranking.record(rows)
    if name == "rest":
        ranking.save(polled_at)
    return status, rows


def bootstrap(ranking, fetcher):
    """실제 동접 순위가 없으면 후보 전체를 한 번 받는다 (rest 기록으로 남김). 약 8분."""
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    log.info("동접 순위가 없어 후보 %d개를 한 번 받는다", len(ranking.candidates))
    run_tier("rest", now, ranking, fetcher, app_ids=ranking.candidates)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", choices=list(TIERS), help="지금 이 단계만 한 번 받고 끝낸다")
    args = ap.parse_args(argv)

    setup_logging("player_counts")
    candidates = load_candidates()
    ranking, fetcher = Ranking(candidates), Fetcher()

    if args.once:
        run_tier(args.once, datetime.now(UTC).replace(microsecond=0), ranking, fetcher)
        return 0

    lock = single_instance("player_counts")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    log.info("동접 수집기 시작: 후보 %d개, 순위 %s", len(candidates), ranking.updated_at or "없음")
    stop = threading.Event()
    threads = [threading.Thread(target=loop, name=name, daemon=True,
                                args=(name, every, lambda t, n=name: run_tier(n, t, ranking, fetcher), stop, offset))
               for name, (_, _, every, offset) in TIERS.items()]
    if not ranking.ready:
        threads.append(threading.Thread(target=bootstrap, args=(ranking, fetcher), name="bootstrap", daemon=True))
    run_forever(threads, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
