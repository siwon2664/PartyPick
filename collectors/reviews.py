"""스팀 리뷰 수집기: 동접 상위 게임의 새 리뷰를 10분마다 받아 파일에 쌓는다 (README 3.1, 3.3, 4.4 최근 평판).

한 줄 = 계약 ① `reviews` 메시지
    {app_id, recommendation_id, voted_up, playtime_at_review, timestamp_created, language} + polled_at
    data/live/reviews/dt=YYYY-MM-DD/hour=HH.jsonl  (한국 날짜·시, 받은 시각 기준)
    data/live/collection_log.jsonl  (source = reviews)
- 본문과 작성자 (steamid)는 저장하지 않는다 (README 보안). playtime_at_review는 분, timestamp_created는 UTC

받는 게임과 순서 (한 바퀴 = 10분, 요청 최대 BUDGET번, 2.5초 간격. 연속 호출하면 429라서)
1. 동접 1~50위: 매 바퀴 새 리뷰
2. 동접 51~550위: 6바퀴에 나눠 (1시간에 한 번씩) 새 리뷰
3. 남은 요청으로 처음 보는 게임의 지난 30일 리뷰를 채운다 (Flink가 최근 30일 긍정 비율을 내려면 필요)
- 게임마다 가장 늦게 본 리뷰 시각과 이어 받을 위치를 data/live/reviews_state.json에 둔다
- 순위는 동접 수집기의 data/live/player_counts_rank.json (실제 동접 순)

`IUserReviewsService/GetAppReviews` (키 없음, filter=1 = 새로 쓴 순, 한 번에 100개)

    python -X utf8 -m collectors.reviews           # 계속 돈다
    python -X utf8 -m collectors.reviews --once    # 지금 한 바퀴만
"""

import argparse
import json
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

from collectors import common
from collectors.common import LIVE, UTC, FetchError, iso_utc, log, loop, request_json, run_forever, \
    setup_logging, single_instance, to_int

URL = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
RAW = "reviews"
STATE_FILE = "reviews_state.json"
INTERVAL = 2.5          # README 3.2: 연속 호출하면 429
EVERY, OFFSET = 600, 180  # 10분마다, 정각에서 3분 밀기 (방송·동접과 겹치지 않게)
BUDGET = 200            # 한 바퀴 요청 수 (200 × 2.5초 ≈ 8분 20초)
TOP, NEXT, SLICES = 50, 500, 6
MAX_NEW_PAGES = 10      # 한 게임 새 리뷰 페이지 (100개씩). 넘으면 사이가 빔 (경고)
MAX_FILL_PAGES = 20     # 한 게임 지난 리뷰 채우기, 한 바퀴에
FILL_DAYS = 30


def message(app_id, rv, polled_at):
    """리뷰 하나 → 한 줄 (본문·작성자 없이). 시각을 못 읽으면 None."""
    ts = to_int(rv.get("timestamp_created"))
    rid = rv.get("recommendationid")
    if ts is None or not rid:
        return None
    return {"app_id": int(app_id), "recommendation_id": str(rid),
            "voted_up": rv.get("voted_up") if isinstance(rv.get("voted_up"), bool) else None,
            "playtime_at_review": to_int((rv.get("author") or {}).get("playtime_at_review")),
            "timestamp_created": iso_utc(datetime.fromtimestamp(ts, timezone.utc)),
            "language": rv.get("language"), "polled_at": polled_at}


class Fetcher:
    def __init__(self, interval=INTERVAL, budget=BUDGET):
        self.session = requests.Session()
        self.interval, self.budget = interval, budget
        self.last, self.used = 0.0, 0

    def left(self):
        return self.budget - self.used

    def page(self, app_id, cursor):
        """(리뷰들, 다음 cursor). 요청을 다 썼으면 FetchError."""
        if self.used >= self.budget:
            raise FetchError("budget")
        wait = self.last + self.interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        self.used += 1
        js = request_json(self.session, "GET", URL, timeout=30, params={
            "appid": app_id, "filter": 1, "languages[0]": "all", "num_per_page": 100, "cursor": cursor})
        resp = js.get("response") or {}
        return resp.get("reviews") or [], resp.get("cursor")


def fetch_new(app_id, st, fetcher, polled_at, rows, now=None):
    """st (newest, newest_ids)보다 새 리뷰를 받는다. 처음 보는 게임이면 첫 페이지 (30일 안)를 받고 채우기 위치를 남긴다."""
    newest, seen = st.get("newest"), set(st.get("newest_ids") or [])
    cutoff = ((now or datetime.now(UTC)) - timedelta(days=FILL_DAYS)).timestamp()
    cursor, top_ts, top_ids = "*", newest, set(seen)
    for n in range(MAX_NEW_PAGES):
        reviews, nxt = fetcher.page(app_id, cursor)
        older = False
        for rv in reviews:
            ts, rid = to_int(rv.get("timestamp_created")), str(rv.get("recommendationid"))
            if ts is None:
                continue
            if newest is not None and (ts < newest or (ts == newest and rid in seen)):
                older = True
                continue
            row = message(app_id, rv, polled_at)
            if row and (newest is not None or ts >= cutoff):
                rows.append(row)
            if top_ts is None or ts > top_ts:
                top_ts, top_ids = ts, {rid}
            elif ts == top_ts:
                top_ids.add(rid)
        if newest is None:  # 처음: 첫 페이지만, 나머지는 채우기로
            st.update(cursor=nxt if reviews and nxt and nxt != cursor else None,
                      done=not (reviews and nxt and nxt != cursor and len(reviews) == 100))
            break
        if older or not reviews or not nxt or nxt == cursor:
            break
        cursor = nxt
    else:
        log.warning("리뷰 %s: 새 리뷰가 %d페이지를 넘어 사이가 빔", app_id, MAX_NEW_PAGES)
    if top_ts is not None:
        st.update(newest=top_ts, newest_ids=sorted(top_ids))


def fill_old(app_id, st, fetcher, polled_at, rows, now):
    """지난 30일까지 거슬러 받는다 (이어 받을 위치 cursor부터)."""
    cutoff = (now - timedelta(days=FILL_DAYS)).timestamp()
    for _ in range(MAX_FILL_PAGES):
        if st.get("done") or not st.get("cursor"):
            st["done"] = True
            return
        cursor = st["cursor"]
        reviews, nxt = fetcher.page(app_id, cursor)
        for rv in reviews:
            ts = to_int(rv.get("timestamp_created"))
            if ts is not None and ts >= cutoff:
                row = message(app_id, rv, polled_at)
                if row:
                    rows.append(row)
        oldest = min((to_int(r.get("timestamp_created")) or 0 for r in reviews), default=0)
        st["cursor"] = nxt if nxt and nxt != cursor else None
        if not reviews or oldest < cutoff or st["cursor"] is None:
            st.update(done=True, cursor=None)


class Collector:
    def __init__(self, path=None):
        self.path = path or LIVE / STATE_FILE
        self.state = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        self.cycle = 0

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state), "utf-8")
        tmp.replace(self.path)

    def plan(self, order, tick):
        """이번 바퀴에 새 리뷰를 볼 게임: 1~50위 전부 + 51~550위의 1/6."""
        top, nxt = order[:TOP], order[TOP:TOP + NEXT]
        part = (tick.hour * 6 + tick.minute // 10) % SLICES
        return top + nxt[part::SLICES], order[:TOP + NEXT]

    def run(self, order, tick, fetcher, stamp, rows):
        new_list, fill_list = self.plan(order, tick)
        now = datetime.now(UTC)
        failed = 0
        try:
            for app in new_list:
                st = self.state.setdefault(str(app), {})
                try:
                    fetch_new(app, st, fetcher, stamp, rows, now)
                except FetchError as e:
                    if str(e) == "budget":
                        raise
                    failed += 1
                    log.warning("리뷰 %s 실패: %s", app, e)
            for app in fill_list:
                st = self.state.get(str(app))
                if st is None or st.get("done") or fetcher.left() <= 0:
                    continue
                try:
                    fill_old(app, st, fetcher, stamp, rows, now)
                except FetchError as e:
                    if str(e) == "budget":
                        raise
                    failed += 1
                    log.warning("리뷰 채우기 %s 실패: %s", app, e)
        except FetchError:  # 요청을 다 씀: 받은 만큼 남기고 다음 바퀴에 이어서
            pass
        finally:
            self.save()
        waiting = sum(1 for a in fill_list if not (self.state.get(str(a)) or {}).get("done", False))
        log.info("리뷰 요청 %d번, 30일 채우기 남은 게임 %d개", fetcher.used, waiting)
        if failed:
            raise FetchError(f"{failed}게임 실패")


def ranking_order():
    from collectors.player_counts import Ranking, load_candidates
    return Ranking(load_candidates()).order


def run_once(tick, collector):
    order = ranking_order()
    fetcher = Fetcher()
    return common.run_cycle(RAW, tick, lambda stamp, rows: collector.run(order, tick, fetcher, stamp, rows))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="지금 한 바퀴만 받고 끝낸다")
    args = ap.parse_args(argv)
    setup_logging("reviews")
    lock = single_instance("reviews")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    collector = Collector()
    if args.once:
        run_once(datetime.now(UTC).replace(second=0, microsecond=0), collector)
        return 0
    log.info("리뷰 수집기 시작: 동접 상위 %d개, %d분마다", TOP + NEXT, EVERY // 60)
    stop = threading.Event()
    threads = [threading.Thread(target=loop, name="reviews", daemon=True,
                                args=("reviews", EVERY, lambda t: run_once(t, collector), stop, OFFSET))]
    run_forever(threads, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
