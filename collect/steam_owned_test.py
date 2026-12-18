"""보유 게임 소규모 시험 수집 (B 담당).

순서: 멀티플레이 게임 시드 선정 -> 최근 리뷰에서 작성자 steamid 수집 -> GetOwnedGames 호출.
- steamid 원문은 메모리에만 두고, 저장은 salt+SHA-256 해시 앞 16자만.
- API 키가 들어간 URL이나 예외 메시지는 출력하지 않음 (예외 클래스와 상태 코드만 기록).

사용:
  python collect/steam_owned_test.py --smoke          # 5명, 응답 형태만 출력
  python collect/steam_owned_test.py --users 1000     # 시험 수집
"""
import argparse, csv, hashlib, io, json, os, random, secrets, sys, time, zipfile
from datetime import datetime, timezone

import pandas as pd
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "steam_owned_test")
META_ZIP = os.path.join(ROOT, "data", "archive (3).zip")
REVIEWS_URL = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"  # 공식, 키 불필요
OWNED_URL = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
INTERVAL = 1.0  # 초당 1회


def load_env(path):
    env = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def get_salt():
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, ".salt")
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(secrets.token_hex(32))
    return open(p).read().strip()


def h(salt, steamid):
    return hashlib.sha256((salt + steamid).encode()).hexdigest()[:16]


_last = [0.0]
def call(url, params, tries=3):
    """반환: (status_code or None, json or None, err_class or None)"""
    for i in range(tries):
        wait = INTERVAL - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = requests.get(url, params=params, timeout=20)
        except requests.RequestException as e:
            err = type(e).__name__
            time.sleep(5)
            continue
        if r.status_code == 429:
            print(f"  429 받음, 60초 대기 ({i+1}/{tries})", flush=True)
            time.sleep(60)
            continue
        if r.status_code != 200:
            return r.status_code, None, None
        try:
            return 200, r.json(), None
        except ValueError:
            return 200, None, "JSONDecodeError"
    return None, None, locals().get("err", "Retry")


def pick_seeds(n_old=25, n_new=25):
    z = zipfile.ZipFile(META_ZIP)
    g = pd.read_csv(z.open("steam_games.csv"),
                    usecols=["app_id", "name", "release_date", "categories", "recommendations"])
    cat = g.categories.fillna("")
    g = g[cat.str.contains("Multi-player|Co-op", regex=True)].copy()
    g["rd"] = pd.to_datetime(g.release_date, errors="coerce")
    g = g.sort_values("recommendations", ascending=False)
    old = g[g.rd < "2023-01-01"].head(n_old)
    new = g[g.rd >= "2023-01-01"].head(n_new)
    s = pd.concat([old, new])
    return [(int(a), str(nm), bool(r >= pd.Timestamp("2023-01-01"))) for a, nm, r in zip(s.app_id, s.name, s.rd)]


def collect_reviewers(seeds, per_game):
    """시드 게임별 최근 리뷰 작성자. 반환: {steamid: info}"""
    users = {}
    for app, name, is_new in seeds:
        code, js, err = call(REVIEWS_URL, {"appid": app, "filter": 1, "languages[0]": "all",
                                           "num_per_page": 100, "cursor": "*"})
        got = 0
        for rv in ((js or {}).get("response") or {}).get("reviews", []):
            a = rv.get("author", {})
            sid = a.get("steamid")
            if not sid or sid in users:
                continue
            users[sid] = {"seed_app_id": app, "seed_is_new": is_new,
                          "author_num_games_owned": a.get("num_games_owned"),  # 이 API엔 없음(None)
                          "author_num_reviews": a.get("num_reviews"),
                          "seed_playtime_forever": a.get("playtime_forever"),
                          "voted_up": rv.get("voted_up")}
            got += 1
            if got >= per_game:
                break
        print(f"  리뷰어 {app:>8} {name[:30]:<30} +{got} (http {code}{', '+err if err else ''})", flush=True)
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
    ap.add_argument("--users", type=int, default=1000)
    ap.add_argument("--per-game", type=int, default=25)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()

    env = load_env(os.path.join(ROOT, ".env"))
    key = env["STEAM_API_KEY"]
    salt = get_salt()

    seeds = pick_seeds() if not a.smoke else pick_seeds(2, 2)
    print(f"시드 게임 {len(seeds)}개 (2023년 이후 {sum(s[2] for s in seeds)}개)", flush=True)
    users = collect_reviewers(seeds, 3 if a.smoke else a.per_game)
    sids = list(users)
    random.Random(0).shuffle(sids)
    sids = sids[: (5 if a.smoke else a.users)]
    print(f"보유 게임 호출 대상 {len(sids)}명", flush=True)

    if a.smoke:
        for sid in sids:
            code, js, err = call(OWNED_URL, {"key": key, "steamid": sid, "include_played_free_games": 1,
                                             "include_appinfo": 0, "skip_unvetted_apps": 0})
            resp = (js or {}).get("response")
            shape = {"http": code, "err": err, "response_keys": sorted(resp.keys()) if isinstance(resp, dict) else None}
            if isinstance(resp, dict) and resp.get("games"):
                shape["game_count"] = resp.get("game_count")
                shape["game_keys"] = sorted({k for x in resp["games"] for k in x})
                _, js2, _ = call(OWNED_URL, {"key": key, "steamid": sid, "include_played_free_games": 1,
                                             "include_appinfo": 1, "skip_unvetted_apps": 0})
                g2 = ((js2 or {}).get("response") or {}).get("games", [])
                shape["game_keys_appinfo1"] = sorted({k for x in g2 for k in x} - {"name", "img_icon_url"})
                shape["played"] = sum(1 for x in resp["games"] if x.get("playtime_forever", 0) > 0)
            shape["author_num_games_owned"] = users[sid]["author_num_games_owned"]
            print("  ", json.dumps(shape, ensure_ascii=False), flush=True)
        return

    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uf = open(os.path.join(OUT, f"users_{run}.csv"), "w", newline="", encoding="utf-8")
    of = open(os.path.join(OUT, f"owned_{run}.csv"), "w", newline="", encoding="utf-8")
    uw = csv.writer(uf); ow = csv.writer(of)
    uw.writerow(["user_hash", "seed_app_id", "seed_is_new", "status", "http", "game_count", "played_count",
                 "author_num_games_owned", "author_num_reviews", "seed_playtime_forever", "voted_up"])
    ow.writerow(["user_hash", "app_id", "playtime_forever", "playtime_2weeks", "rtime_last_played"])
    t0 = time.time(); n429 = 0
    for i, sid in enumerate(sids, 1):
        code, js, err = call(OWNED_URL, {"key": key, "steamid": sid, "include_played_free_games": 1,
                                         "include_appinfo": 0, "skip_unvetted_apps": 0})
        status, games = classify(js) if code == 200 else ("error", [])
        u = users[sid]; uh = h(salt, sid)
        for x in games:
            ow.writerow([uh, x.get("appid"), x.get("playtime_forever", 0), x.get("playtime_2weeks", 0),
                         x.get("rtime_last_played", 0)])
        uw.writerow([uh, u["seed_app_id"], u["seed_is_new"], status, code if code else err,
                     len(games), sum(1 for x in games if x.get("playtime_forever", 0) > 0),
                     u["author_num_games_owned"], u["author_num_reviews"], u["seed_playtime_forever"], u["voted_up"]])
        if i % 50 == 0:
            uf.flush(); of.flush()
            print(f"  {i}/{len(sids)}  {(time.time()-t0)/i:.2f}s/명", flush=True)
    uf.close(); of.close()
    meta = {"run": run, "users": len(sids), "seeds": seeds, "seconds": round(time.time() - t0),
            "params": {"include_played_free_games": 1, "filter": "recent", "per_game": a.per_game},
            "privacy": "steamid는 salt+SHA-256 앞 16자만 저장, 리뷰 본문 미저장"}
    json.dump(meta, open(os.path.join(OUT, f"meta_{run}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("완료", run, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
