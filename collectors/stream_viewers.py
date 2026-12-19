"""방송 수집기: Twitch, 치지직, SOOP 라이브 목록을 5분마다 받아 파일에 쌓는다 (B 인수인계 3번).

한 줄 = 계약 ① `stream-viewers` 메시지 (README 3.3). Kafka가 준비되면 이 파일을 처음부터 다시 넣는다.
    data/live/stream_viewers/{twitch,chzzk,soop}/dt=YYYY-MM-DD/hour=HH.jsonl  (한국 날짜·시)
    data/live/collection_log.jsonl  (한 바퀴마다 source, polled_at, status, row_count)

    python -X utf8 -m collectors.stream_viewers            # 계속 돈다 (5분마다)
    python -X utf8 -m collectors.stream_viewers --once     # 지금 한 바퀴만
    python -X utf8 -m collectors.stream_viewers --once --platform soop
"""

import argparse
import sys
import threading
import time
from datetime import datetime

import requests

from collectors.common import (LIVE, UTC, FetchError, append_jsonl, iso_utc, kst_naive_to_utc, load_env, log,
                               next_tick, partition_path, request_json, safe_error, setup_logging, to_int, to_str,
                               write_collection_log)

EVERY_SEC = 300
TWITCH_MAX = 1000          # 시청자 많은 순 상위 약 1,000개 (README 4.5의 하루 30만 건과 맞춤)
SOOP_PAGE = 60
CATEGORY_REFRESH_SEC = 24 * 3600
PLATFORMS = ("twitch", "chzzk", "soop")


def message(platform, stream_id, category_id, category_name, title, viewer_count, language, started_at, polled_at):
    """계약 ①의 항목 순서 그대로. 모르는 값도 빼지 않고 None."""
    return {"platform": platform, "stream_id": to_str(stream_id), "category_id": to_str(category_id),
            "category_name": to_str(category_name), "title": title, "viewer_count": to_int(viewer_count),
            "language": to_str(language), "started_at": started_at, "polled_at": polled_at}


def dedupe(rows):
    """페이지를 넘기는 동안 순위가 바뀌어 같은 방송이 두 번 나올 수 있다. 처음 것만 남긴다."""
    seen, out = set(), []
    for r in rows:
        if r["stream_id"] is not None and r["stream_id"] in seen:
            continue
        seen.add(r["stream_id"])
        out.append(r)
    return out


# ---------- 플랫폼별 한 줄 만들기 ----------

def twitch_row(s, polled_at):
    return message("twitch", s.get("id"), s.get("game_id"), s.get("game_name"), s.get("title"),
                   s.get("viewer_count"), s.get("language"), s.get("started_at") or None, polled_at)


def chzzk_row(s, polled_at):
    # 치지직 응답에는 언어가 없다 → None
    return message("chzzk", s.get("liveId"), s.get("liveCategory"), s.get("liveCategoryValue"), s.get("liveTitle"),
                   s.get("concurrentUserCount"), None, kst_naive_to_utc(s.get("openDate")), polled_at)


def soop_row(s, polled_at, categories):
    # SOOP 목록에는 카테고리 이름과 언어가 없다. 이름은 카테고리 목록에서 찾고, 언어는 None
    cate = to_str(s.get("broad_cate_no"))
    return message("soop", s.get("broad_no"), cate, categories.get(cate), s.get("broad_title"),
                   s.get("total_view_cnt"), None, kst_naive_to_utc(s.get("broad_start")), polled_at)


# ---------- 플랫폼별 받기 ----------

class Twitch:
    name = "twitch"

    def __init__(self, env):
        self.env, self.s, self.token = env, requests.Session(), None

    def _token(self):
        js = request_json(self.s, "POST", "https://id.twitch.tv/oauth2/token",
                          data={"client_id": self.env["TWITCH_CLIENT_ID"],
                                "client_secret": self.env["TWITCH_CLIENT_SECRET"],
                                "grant_type": "client_credentials"})
        self.token = js["access_token"]

    def _get(self, params):
        for again in (True, False):
            if self.token is None:
                self._token()
            hdr = {"Client-Id": self.env["TWITCH_CLIENT_ID"], "Authorization": f"Bearer {self.token}"}
            try:
                return request_json(self.s, "GET", "https://api.twitch.tv/helix/streams", headers=hdr, params=params)
            except FetchError as e:
                if getattr(e, "status", None) == 401 and again:  # 토큰이 끝남 → 새로 받기
                    self.token = None
                    continue
                raise

    def fetch(self, polled_at, rows):
        after = None
        while len(rows) < TWITCH_MAX:
            params = {"first": min(100, TWITCH_MAX - len(rows))}
            if after:
                params["after"] = after
            js = self._get(params)
            rows += [twitch_row(s, polled_at) for s in js.get("data", [])]
            after = (js.get("pagination") or {}).get("cursor")
            if not after or not js.get("data"):
                break


class Chzzk:
    name = "chzzk"

    def __init__(self, env):
        self.env, self.s = env, requests.Session()

    def fetch(self, polled_at, rows):
        hdr = {"Client-Id": self.env["CHZZK_CLIENT_ID"], "Client-Secret": self.env["CHZZK_CLIENT_SECRET"]}
        nxt, seen = None, set()
        while True:
            params = {"size": 20}
            if nxt:
                params["next"] = nxt
            js = request_json(self.s, "GET", "https://openapi.chzzk.naver.com/open/v1/lives",
                              headers=hdr, params=params)
            content = js.get("content") or {}
            data = content.get("data") or []
            rows += [chzzk_row(s, polled_at) for s in data]
            nxt = (content.get("page") or {}).get("next")
            if not nxt or not data or nxt in seen:  # 마지막 페이지 (같은 커서가 다시 오면 멈춘다)
                break
            seen.add(nxt)


class Soop:
    name = "soop"

    def __init__(self, env):
        self.env, self.s = env, requests.Session()
        self.categories, self.categories_at = {}, 0.0

    def _refresh_categories(self):
        if self.categories and time.time() - self.categories_at < CATEGORY_REFRESH_SEC:
            return
        try:
            js = request_json(self.s, "GET", "https://openapi.sooplive.com/broad/category/list",
                              params={"client_id": self.env["SOOP_CLIENT_ID"]})
        except FetchError as e:  # 이름을 못 받아도 방송 목록은 받는다 (이름은 None)
            log.warning("soop 카테고리 실패: %s", safe_error(e))
            return
        names = {}
        for top in js.get("broad_category") or []:
            names[to_str(top.get("cate_no"))] = top.get("cate_name")
            for c in top.get("child") or []:
                names[to_str(c.get("cate_no"))] = c.get("cate_name")
        if names:
            self.categories, self.categories_at = names, time.time()
            log.info("soop 카테고리 %d개", len(names))

    def fetch(self, polled_at, rows):
        self._refresh_categories()
        page, total = 1, None
        while True:
            js = request_json(self.s, "GET", "https://openapi.sooplive.com/broad/list",
                              params={"client_id": self.env["SOOP_CLIENT_ID"], "page_no": page})
            data = js.get("broad") or []
            total = to_int(js.get("total_cnt")) if total is None else total
            rows += [soop_row(s, polled_at, self.categories) for s in data]
            if not data or len(data) < SOOP_PAGE or (total is not None and page * SOOP_PAGE >= total):
                break
            page += 1


# ---------- 한 바퀴 ----------

def run_cycle(fetcher, polled_at):
    """받은 만큼 저장하고 수집 기록을 남긴다. 중간에 실패하면 partial, 하나도 못 받으면 fail."""
    source = f"stream_viewers/{fetcher.name}"
    stamp = iso_utc(polled_at)
    started = time.monotonic()
    collected, error = [], None
    try:
        fetcher.fetch(stamp, collected)  # 중간에 실패해도 그때까지 받은 줄은 collected에 남는다
    except Exception as e:  # 한 곳이 실패해도 다른 곳과 다음 바퀴는 계속 돈다
        error = safe_error(e)
    rows = dedupe(collected)
    append_jsonl(partition_path(source, polled_at), rows)
    status = "ok" if error is None and rows else ("partial" if rows else "fail")
    write_collection_log(source, polled_at, status, len(rows))
    log.info("%s %s %s %d줄 %.1f초%s", fetcher.name, stamp, status, len(rows), time.monotonic() - started,
             f" ({error})" if error else "")
    return status, rows


def loop(fetcher, stop):
    """5분 배수 시각마다 한 바퀴. 늦어서 지난 시각은 건너뛰고 다음 배수를 기다린다."""
    while not stop.is_set():
        tick = next_tick(datetime.now(UTC), EVERY_SEC)
        if stop.wait(max(0.0, (tick - datetime.now(UTC)).total_seconds())):
            break
        try:
            run_cycle(fetcher, tick)
        except Exception as e:  # 저장 실패 등. 멈추지 않고 다음 바퀴로
            log.error("%s %s 바퀴 오류: %s", fetcher.name, iso_utc(tick), safe_error(e))


def single_instance():
    """같은 수집기가 두 번 켜지면 줄이 두 배가 된다. 잠금 파일로 막는다 (Windows)."""
    LIVE.mkdir(parents=True, exist_ok=True)
    f = open(LIVE / "stream_viewers.lock", "a+")
    try:
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:
        import fcntl
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None
    except OSError:
        return None
    return f


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="지금 한 바퀴만 돌고 끝낸다")
    ap.add_argument("--platform", choices=PLATFORMS, action="append")
    args = ap.parse_args(argv)

    setup_logging("stream_viewers")
    env = load_env()
    fetchers = [cls(env) for cls in (Twitch, Chzzk, Soop) if cls.name in (args.platform or PLATFORMS)]

    if args.once:
        now = datetime.now(UTC).replace(microsecond=0)
        threads = [threading.Thread(target=run_cycle, args=(f, now), name=f.name) for f in fetchers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return 0

    lock = single_instance()
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    log.info("방송 수집기 시작: %s, %d초마다", ", ".join(f.name for f in fetchers), EVERY_SEC)
    stop = threading.Event()
    threads = [threading.Thread(target=loop, args=(f, stop), name=f.name, daemon=True) for f in fetchers]
    for t in threads:
        t.start()
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(1)
    except KeyboardInterrupt:
        stop.set()
        log.info("멈춤")
    return 0


if __name__ == "__main__":
    sys.exit(main())
