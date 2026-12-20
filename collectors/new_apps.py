"""스팀 새 앱 수집기: 하루 한 번 바뀌거나 새로 생긴 스팀 게임 목록을 받아 파일에 쌓는다 (README 3.2 "Steam 앱 목록, 하루,
신작 감지", 3.3 `new-apps`).

한 줄 = 계약 ① `new-apps` 메시지 {app_id, name, last_modified} + 더한 항목 polled_at, in_games
    data/live/new_apps/dt=YYYY-MM-DD/hour=HH.jsonl  (한국 날짜·시)
    data/live/collection_log.jsonl  (source = new_apps)

- `IStoreService/GetAppList` (키 필요, 공식)로 게임만 (DLC·소프트웨어 빼고), `if_modified_since` = 지난번에 다 받은 시각.
  5만 개씩 넘겨 받는다 (1.5초 간격). 처음에는 지난 7일
- `last_modified`는 스팀이 그 앱 정보를 마지막으로 고친 시각 (UTC). 새로 나온 게임과 정보가 바뀐 게임이 함께 온다
- `in_games`: 공유 게임 데이터 (data/01_games/games.parquet, 25.6만 개)에 있으면 true. false면 우리에게 새 게임 (신작)
- 다 받았을 때만 다음 기준 시각을 앞으로 옮긴다. 중간에 실패하면 다음 날 같은 기준으로 다시 받는다 (중복은 /clean에서 뺀다)
- 매일 05:30 KST (06:00 일 배치 전)

    python -X utf8 -m collectors.new_apps           # 계속 돈다
    python -X utf8 -m collectors.new_apps --once    # 지금 한 번만
"""

import argparse
import json
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

import requests

from collectors import common
from collectors.common import (LIVE, ROOT, UTC, iso_utc, load_env, log, loop, request_json, run_forever, setup_logging,
                               single_instance, to_int)

URL = "https://api.steampowered.com/IStoreService/GetAppList/v1/"
RAW = "new_apps"
PAGE = 50000
INTERVAL = 1.5
FIRST_DAYS = 7
EVERY, OFFSET = 86400, 73800          # 매일 20:30 UTC = 05:30 KST
STATE = "new_apps_state.json"
GAMES = ROOT / "data" / "01_games" / "games.parquet"
READ_GAMES = """
import json, sys
import pandas as pd
print(json.dumps(pd.read_parquet(sys.argv[1], columns=["app_id"]).app_id.astype(int).tolist()))
"""


def known_games(path=GAMES):
    """공유 게임 데이터의 app_id들. pandas는 따로 띄운 파이썬에서만 쓴다 (이 수집기에 올려 두면 메모리를 많이 씀)."""
    out = subprocess.run([sys.executable, "-X", "utf8", "-c", READ_GAMES, str(path)], capture_output=True, timeout=300,
                         check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return set(json.loads(out.stdout))


def message(app, polled_at, known):
    """GetAppList 앱 하나 → 한 줄. app_id가 없으면 None."""
    app_id = to_int(app.get("appid"))
    if app_id is None:
        return None
    lm = to_int(app.get("last_modified"))
    return {"app_id": app_id, "name": app.get("name") or None,
            "last_modified": iso_utc(datetime.fromtimestamp(lm, UTC)) if lm else None,
            "polled_at": polled_at, "in_games": app_id in known}


class State:
    """다음에 물을 기준 시각 (Unix 초)."""

    def __init__(self, path=None):
        self.path = path or LIVE / STATE

    def since(self, now):
        if self.path.exists():
            return int(json.loads(self.path.read_text("utf-8"))["since"])
        return int((now - timedelta(days=FIRST_DAYS)).timestamp())

    def save(self, since):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"since": int(since)}), "utf-8")
        tmp.replace(self.path)


class Fetcher:
    def __init__(self, key, known, interval=INTERVAL):
        self.session, self.key, self.known, self.interval = requests.Session(), key, known, interval

    def pages(self, since):
        last = 0
        while True:
            js = request_json(self.session, "GET", URL, timeout=60, params={
                "key": self.key, "if_modified_since": since, "include_games": "true", "include_dlc": "false",
                "include_software": "false", "include_videos": "false", "include_hardware": "false",
                "max_results": PAGE, "last_appid": last})
            resp = js.get("response") or {}
            yield resp.get("apps") or []
            if not resp.get("have_more_results"):
                return
            last = resp["last_appid"]
            time.sleep(self.interval)

    def fetch(self, since, polled_at, rows):
        for apps in self.pages(since):
            for app in apps:
                row = message(app, polled_at, self.known)
                if row:
                    rows.append(row)


def run_once(tick, fetcher, state):
    since = state.since(tick)
    status, rows = common.run_cycle(RAW, tick, lambda stamp, rows: fetcher.fetch(since, stamp, rows))
    if status == "ok":   # 다 받았을 때만 (바뀐 게임이 하루에 하나도 없을 일은 없다)
        state.save(tick.timestamp())
    new = sum(1 for r in rows if not r["in_games"])
    log.info("새 앱: 바뀐 게임 %d개, 그중 우리 데이터에 없는 게임 %d개 (기준 %s)", len(rows), new,
             iso_utc(datetime.fromtimestamp(since, UTC)))
    return status, rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="지금 한 번만 받고 끝낸다")
    args = ap.parse_args(argv)
    setup_logging("new_apps")
    key = load_env().get("STEAM_API_KEY")
    if not key:
        log.error("STEAM_API_KEY가 .env에 없다")
        return 1
    if not args.once:
        lock = single_instance("new_apps")
        if lock is None:
            log.info("이미 켜져 있어 끝낸다")
            return 0
    fetcher, state = Fetcher(key, known_games()), State()
    if args.once:
        run_once(datetime.now(UTC).replace(second=0, microsecond=0), fetcher, state)
        return 0
    log.info("새 앱 수집기 시작: 매일 05:30 KST, 공유 게임 %d개", len(fetcher.known))
    stop = threading.Event()
    threads = [threading.Thread(target=loop, name="new_apps", daemon=True,
                                args=("new_apps", EVERY, lambda t: run_once(t, fetcher, state), stop, OFFSET))]
    run_forever(threads, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
