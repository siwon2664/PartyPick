"""스팀 가격 수집기: 추천 후보 게임의 한국 상점 가격을 1시간마다 받아 파일에 쌓는다 (README 3.3, 4.9).

한 줄 = 계약 ① `prices` 메시지 (README 3.3)
    {app_id, currency, initial, final, discount_pct, polled_at} + 더한 항목 discount_end_at
    data/live/prices/dt=YYYY-MM-DD/hour=HH.jsonl  (한국 날짜·시)
    data/live/collection_log.jsonl  (source = prices)

- `IStoreBrowseService/GetItems` (키 없음)로 100개씩. 후보 약 2.4만 개 → 한 바퀴 약 243번, 1.5초 간격 (약 6분)
- 가격은 원 단위 정수 (`*_in_cents` ÷ 100). `discount_pct`는 0~1 (README 4.7 비율 규칙. 스팀은 0~100)
- 무료 게임은 0원. 상점에 있는데 살 수 없는 게임 (출시 전 등)은 가격 null (모르는 값). 상점에 없는 게임은 줄을 남기지 않는다
- 매시 10분에 돈다 (정각은 방송·동접 수집과 겹쳐서)

    python -X utf8 -m collectors.prices           # 계속 돈다
    python -X utf8 -m collectors.prices --once    # 지금 한 바퀴만
"""

import argparse
import json
import sys
import threading
import time
from datetime import datetime, timezone

import requests

from collectors import common
from collectors.common import UTC, FetchError, iso_utc, log, loop, request_json, run_forever, setup_logging, \
    single_instance, to_int

URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
RAW = "prices"
BATCH = 100          # 250개부터 주소가 너무 길어 414 (collect/steam_store_items.py)
INTERVAL = 1.5       # 지난 수집에서 이 간격으로 429 없이 받음
EVERY, OFFSET = 3600, 600


def won(cents):
    v = to_int(cents)
    return None if v is None else v // 100


def message(app_id, item, polled_at):
    """GetItems store_item 하나 → 한 줄. 상점에 없으면 (success != 1) None."""
    if not item or item.get("success") != 1:
        return None
    opt = item.get("best_purchase_option")
    if opt:
        final = won(opt.get("final_price_in_cents"))
        initial = won(opt.get("original_price_in_cents")) if opt.get("original_price_in_cents") else final
        pct = to_int(opt.get("discount_pct")) or 0
        ends = [to_int(d.get("discount_end_date")) for d in opt.get("active_discounts") or []]
        ends = [e for e in ends if e]
        end_at = iso_utc(datetime.fromtimestamp(min(ends), timezone.utc)) if ends and pct else None
        discount = round(pct / 100, 4) if final is not None else None
    elif item.get("is_free"):
        final = initial = 0
        discount, end_at = 0.0, None
    else:
        final = initial = discount = end_at = None
    return {"app_id": int(app_id), "currency": "KRW", "initial": initial, "final": final, "discount_pct": discount,
            "polled_at": polled_at, "discount_end_at": end_at}


class Fetcher:
    def __init__(self, interval=INTERVAL):
        self.session = requests.Session()
        self.interval = interval
        self.last = 0.0

    def batch(self, app_ids):
        wait = self.last + self.interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        inp = {"ids": [{"appid": int(a)} for a in app_ids],
               "context": {"language": "koreana", "country_code": "KR"}, "data_request": {}}
        js = request_json(self.session, "GET", URL, params={"input_json": json.dumps(inp)}, timeout=60)
        items = (js.get("response") or {}).get("store_items") or []
        if len(items) != len(app_ids):
            raise FetchError(f"응답 {len(items)}개 / 요청 {len(app_ids)}개")
        return items

    def fetch(self, app_ids, polled_at, rows):
        """묶음 하나가 실패해도 나머지는 받는다. 실패한 묶음 수는 끝에 알린다 (→ partial)."""
        failed = 0
        for i in range(0, len(app_ids), BATCH):
            chunk = app_ids[i:i + BATCH]
            try:
                items = self.batch(chunk)
            except FetchError as e:
                failed += 1
                log.warning("가격 묶음 %d 실패: %s", i // BATCH, e)
                continue
            for app_id, item in zip(chunk, items):  # 응답은 요청 순서와 같다
                if item.get("id") not in (None, 0, app_id) and item.get("success") == 1:
                    log.warning("순서 다름 %s != %s, 이 묶음을 버림", app_id, item.get("id"))
                    failed += 1
                    break
                row = message(app_id, item, polled_at)
                if row:
                    rows.append(row)
        if failed:
            raise FetchError(f"{failed}묶음 실패")


def run_once(tick, app_ids, fetcher):
    return common.run_cycle(RAW, tick, lambda stamp, rows: fetcher.fetch(app_ids, stamp, rows))


def main(argv=None):
    from collectors.player_counts import load_candidates
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="지금 한 바퀴만 받고 끝낸다")
    args = ap.parse_args(argv)
    setup_logging("prices")
    app_ids = sorted(load_candidates())
    fetcher = Fetcher()
    if args.once:
        run_once(datetime.now(UTC).replace(second=0, microsecond=0), app_ids, fetcher)
        return 0
    lock = single_instance("prices")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    log.info("가격 수집기 시작: 후보 %d개, 매시 %d분", len(app_ids), OFFSET // 60)
    stop = threading.Event()
    threads = [threading.Thread(target=loop, name="prices", daemon=True,
                                args=("prices", EVERY, lambda t: run_once(t, app_ids, fetcher), stop, OFFSET))]
    run_forever(threads, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
