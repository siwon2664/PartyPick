"""보유 게임 본 수집 (B 담당, 1회성 배치).

조건 (README 결정 기록): steamid 원본은 저장하지 않고 salt+SHA-256 해시 앞 16자만 저장,
수만 명 이하, 재배포 금지. salt는 시험 수집과 같은 값을 써서 해시가 서로 이어지게 함.

흐름: 멀티플레이 시드 게임 -> 최근 리뷰 작성자(메모리에만) -> 리뷰 많이 쓴 순으로 GetOwnedGames.
중간에 끊기면 같은 명령으로 다시 실행: 리뷰어를 다시 모은 뒤 이미 처리한 해시는 건너뜀.

  python collect/steam_owned_full.py --smoke                 # 5명만, 파일 저장 안 함
  python collect/steam_owned_full.py --target-ok 20000 --max-calls 50000
"""
import argparse, csv, hashlib, json, os, secrets, shutil, sys, time, zipfile
from datetime import datetime, timezone

import pandas as pd
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "steam_owned")
TEST_SALT = os.path.join(ROOT, "data", "raw", "steam_owned_test", ".salt")
META_ZIP = os.path.join(ROOT, "data", "archive (3).zip")
REVIEWS_URL = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
OWNED_URL = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
DAILY_CAP = 90000  # 약관 한도 100,000회/일보다 낮게

USER_COLS = ["user_hash", "seed_app_id", "seed_is_new", "status", "http", "game_count", "played_count",
             "author_num_reviews", "seed_playtime_forever", "voted_up", "collected_at"]
OWNED_COLS = ["user_hash", "app_id", "playtime_forever", "playtime_2weeks"]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_env(path):
    env = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def get_salt():
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, ".salt")
    if not os.path.exists(p):
        if os.path.exists(TEST_SALT):
            shutil.copyfile(TEST_SALT, p)
        else:
            open(p, "w").write(secrets.token_hex(32))
    return open(p).read().strip()


def h(salt, sid):
    return hashlib.sha256((salt + sid).encode()).hexdigest()[:16]


class Caller:
    """호출 간격 유지, 429는 물러섰다 재시도, 403은 즉시 중단. 키가 든 URL·예외 문구는 출력하지 않음."""

    def __init__(self, interval, state_path):
        self.interval, self.last = interval, 0.0
        self.state_path = state_path
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        st = json.load(open(state_path)) if os.path.exists(state_path) else {}
        self.day, self.count = today, (st.get("count", 0) if st.get("day") == today else 0)

    def _tick(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.day:
            self.day, self.count = today, 0
        if self.count >= DAILY_CAP:
            log(f"오늘 호출 {self.count}회로 상한 도달, 중단 (내일 다시 실행)")
            sys.exit(0)
        self.count += 1
        if self.count % 100 == 0:
            json.dump({"day": self.day, "count": self.count}, open(self.state_path, "w"))

    def get(self, url, params, interval=None):
        gap = interval or self.interval
        for attempt in range(5):
            wait = gap - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            self._tick()
            try:
                r = requests.get(url, params=params, timeout=20)
            except requests.RequestException as e:
                log(f"  네트워크 오류 {type(e).__name__}, 10초 후 재시도")
                time.sleep(10)
                continue
            if r.status_code == 429:
                log(f"  429, {120 * (attempt + 1)}초 대기")
                time.sleep(120 * (attempt + 1))
                continue
            if r.status_code == 403:
                log("  403 받음: 키가 막혔거나 권한 문제. 즉시 중단")
                sys.exit(2)
            if r.status_code != 200:
                return r.status_code, None
            try:
                return 200, r.json()
            except ValueError:
                return 200, None
        log("  재시도 5회 실패, 중단")
        sys.exit(3)


def pick_seeds(n_old, n_new):
    g = pd.read_csv(zipfile.ZipFile(META_ZIP).open("steam_games.csv"),
                    usecols=["app_id", "name", "release_date", "categories", "recommendations"])
    g = g[g.categories.fillna("").str.contains("Multi-player|Co-op")].copy()
    g["rd"] = pd.to_datetime(g.release_date, errors="coerce")
    g = g.sort_values("recommendations", ascending=False)
    s = pd.concat([g[g.rd < "2023-01-01"].head(n_old), g[g.rd >= "2023-01-01"].head(n_new)])
    return [(int(a), str(n), bool(r >= pd.Timestamp("2023-01-01"))) for a, n, r in zip(s.app_id, s.name, s.rd)]


def collect_reviewers(caller, seeds, pages):
    users = {}
    for i, (app, name, is_new) in enumerate(seeds, 1):
        cursor, got = "*", 0
        for _ in range(pages):
            code, js = caller.get(REVIEWS_URL, {"appid": app, "filter": 1, "languages[0]": "all",
                                                "num_per_page": 100, "cursor": cursor}, interval=2.5)
            resp = (js or {}).get("response") or {}
            for rv in resp.get("reviews", []):
                a = rv.get("author", {})
                sid = a.get("steamid")
                if sid and sid not in users:
                    users[sid] = {"seed_app_id": app, "seed_is_new": is_new,
                                  "author_num_reviews": a.get("num_reviews") or 0,
                                  "seed_playtime_forever": a.get("playtime_forever"),
                                  "voted_up": rv.get("voted_up")}
                    got += 1
            nxt = resp.get("cursor")
            if not nxt or nxt == cursor or not resp.get("reviews"):
                break
            cursor = nxt
        if i % 25 == 0 or i == len(seeds):
            log(f"리뷰어 수집 {i}/{len(seeds)} 게임, 누적 {len(users)}명")
    return users


def classify(js):
    resp = (js or {}).get("response")
    if resp is None:
        return "error", []
    if "game_count" not in resp:
        return "private", []
    games = resp.get("games", [])
    if not games:
        return "empty", []
    if sum(x.get("playtime_forever", 0) for x in games) == 0:
        return "playtime_hidden", games
    return "ok", games


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds-old", type=int, default=150)
    ap.add_argument("--seeds-new", type=int, default=150)
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--target-ok", type=int, default=20000)
    ap.add_argument("--max-calls", type=int, default=50000)
    ap.add_argument("--interval", type=float, default=1.0, help="보유 게임 호출 간격 (초)")
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()

    key = load_env(os.path.join(ROOT, ".env"))["STEAM_API_KEY"]
    salt = get_salt()
    caller = Caller(a.interval, os.path.join(OUT, ".calls_today.json"))
    uf_path, of_path = os.path.join(OUT, "users.csv"), os.path.join(OUT, "owned.csv")

    done, ok_done = set(), 0
    if os.path.exists(uf_path):
        prev = pd.read_csv(uf_path, usecols=["user_hash", "status"])
        done, ok_done = set(prev.user_hash), int((prev.status == "ok").sum())
        log(f"이어서 수집: 이미 처리 {len(done)}명 (공개 {ok_done}명)")

    seeds = pick_seeds(2, 2) if a.smoke else pick_seeds(a.seeds_old, a.seeds_new)
    log(f"시드 게임 {len(seeds)}개 (2023년 이후 {sum(s[2] for s in seeds)}개)")
    users = collect_reviewers(caller, seeds, 1 if a.smoke else a.pages)
    queue = sorted((s for s in users if h(salt, s) not in done),
                   key=lambda s: -users[s]["author_num_reviews"])
    if a.smoke:
        queue = queue[:5]
    log(f"보유 게임 호출 대기 {len(queue)}명 (리뷰 많이 쓴 순)")

    if not a.smoke:
        new_u, new_o = not os.path.exists(uf_path), not os.path.exists(of_path)
        uf = open(uf_path, "a", newline="", encoding="utf-8")
        of = open(of_path, "a", newline="", encoding="utf-8")
        uw, ow = csv.writer(uf), csv.writer(of)
        if new_u: uw.writerow(USER_COLS)
        if new_o: ow.writerow(OWNED_COLS)

    t0, calls, stat = time.time(), 0, {}
    for sid in queue:
        if ok_done >= a.target_ok or calls >= a.max_calls:
            break
        code, js = caller.get(OWNED_URL, {"key": key, "steamid": sid, "include_played_free_games": 1,
                                          "include_appinfo": 0, "skip_unvetted_apps": 0})
        calls += 1
        status, games = classify(js) if code == 200 else ("error", [])
        stat[status] = stat.get(status, 0) + 1
        ok_done += status == "ok"
        if a.smoke:
            log(f"  상태 {status}, 게임 {len(games)}개")
            continue
        u, uh = users[sid], h(salt, sid)
        for x in games:
            ow.writerow([uh, x.get("appid"), x.get("playtime_forever", 0), x.get("playtime_2weeks", 0)])
        uw.writerow([uh, u["seed_app_id"], u["seed_is_new"], status, code, len(games),
                     sum(1 for x in games if x.get("playtime_forever", 0) > 0),
                     u["author_num_reviews"], u["seed_playtime_forever"], u["voted_up"],
                     datetime.now(timezone.utc).isoformat(timespec="seconds")])
        if calls % 200 == 0:
            uf.flush(); of.flush()
            el = time.time() - t0
            log(f"보유 게임 {calls}회, 누적 공개 {ok_done}명, {el / calls:.2f}s/회, 상태 {stat}")

    if not a.smoke:
        uf.close(); of.close()
        json.dump({"finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "calls_this_run": calls, "ok_total": ok_done, "status_this_run": stat,
                   "seeds": len(seeds), "args": vars(a),
                   "privacy": "steamid 원본 미저장, salt+SHA-256 앞 16자, 재배포 금지"},
                  open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"완료: 이번 실행 {calls}회, 누적 공개 {ok_done}명, 상태 {stat}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
