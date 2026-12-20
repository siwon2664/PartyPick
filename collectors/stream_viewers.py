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

from collectors import common
from collectors.common import (UTC, FetchError, kst_naive_to_utc, load_env, log, loop, request_json, run_forever,
                               safe_error, setup_logging, single_instance, to_int, to_str)

EVERY_SEC = 300
TWITCH_MAX = 1000          # 시청자 많은 순 상위 약 1,000개 (README 4.5의 하루 30만 건과 맞춤)
SOOP_PAGE = 60
CATEGORY_REFRESH_SEC = 24 * 3600
PLATFORMS = ("twitch", "chzzk", "soop")


def message(platform, stream_id, category_id, category_name, title, viewer_count, language, started_at, polled_at,
            channel_id=None, channel_name=None, thumbnail_url=None, adult=None):
    """계약 ①의 항목 순서 그대로. 모르는 값도 빼지 않고 None.
    12/20 더함: channel_id (방송 주소를 만드는 채널 값: Twitch 로그인 이름, 치지직 채널 ID, SOOP 방송인 ID),
    channel_name (방송인 이름), thumbnail_url, adult (성인 방송이면 true)."""
    return {"platform": platform, "stream_id": to_str(stream_id), "category_id": to_str(category_id),
            "category_name": to_str(category_name), "title": title, "viewer_count": to_int(viewer_count),
            "language": to_str(language), "started_at": started_at, "polled_at": polled_at,
            "channel_id": to_str(channel_id), "channel_name": to_str(channel_name),
            "thumbnail_url": thumb(thumbnail_url), "adult": adult}


def thumb(url):
    """크기 자리 ({width}x{height}, {type})를 채우고 //로 시작하면 https:를 붙인다."""
    url = to_str(url)
    if not url:
        return None
    url = url.replace("{width}x{height}", "440x248").replace("{type}", "480")
    return "https:" + url if url.startswith("//") else url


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
                   s.get("viewer_count"), s.get("language"), s.get("started_at") or None, polled_at,
                   s.get("user_login"), s.get("user_name"), s.get("thumbnail_url"),
                   s.get("is_mature") if isinstance(s.get("is_mature"), bool) else None)


def chzzk_row(s, polled_at):
    # 치지직 응답에는 언어가 없다 → None
    return message("chzzk", s.get("liveId"), s.get("liveCategory"), s.get("liveCategoryValue"), s.get("liveTitle"),
                   s.get("concurrentUserCount"), None, kst_naive_to_utc(s.get("openDate")), polled_at,
                   s.get("channelId"), s.get("channelName"), s.get("liveThumbnailImageUrl"),
                   s.get("adult") if isinstance(s.get("adult"), bool) else None)


def soop_row(s, polled_at, categories):
    # SOOP 목록에는 카테고리 이름과 언어가 없다. 이름은 카테고리 목록에서 찾고, 언어는 None
    cate = to_str(s.get("broad_cate_no"))
    grade = to_str(s.get("broad_grade"))
    return message("soop", s.get("broad_no"), cate, categories.get(cate), s.get("broad_title"),
                   s.get("total_view_cnt"), None, kst_naive_to_utc(s.get("broad_start")), polled_at,
                   s.get("user_id"), s.get("user_nick"), s.get("broad_thumb"),
                   None if grade is None else grade == "19")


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
    """한 플랫폼 한 바퀴. 같은 방송이 두 번 나오면 처음 것만 남긴다."""
    return common.run_cycle(f"stream_viewers/{fetcher.name}", polled_at, fetcher.fetch, clean=dedupe)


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

    lock = single_instance("stream_viewers")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    log.info("방송 수집기 시작: %s, %d초마다", ", ".join(f.name for f in fetchers), EVERY_SEC)
    stop = threading.Event()
    threads = [threading.Thread(target=loop, args=(f.name, EVERY_SEC, lambda t, f=f: run_cycle(f, t), stop),
                                name=f.name, daemon=True) for f in fetchers]
    run_forever(threads, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
