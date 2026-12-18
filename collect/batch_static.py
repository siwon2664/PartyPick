"""실시간이 아닌 1회성 기준 데이터 수집 (B 담당).

- SOOP 카테고리 목록        -> 카테고리 번호 -> 이름 사전
- Twitch 인기 게임 목록      -> Twitch 게임 ID <-> igdb_id
- Steam 전체 앱 목록         -> app_id <-> 이름 (매핑 표 후보)
- IGDB external_games       -> IGDB 게임 <-> Steam app_id / Twitch 게임 ID
- IGDB multiplayer_modes    -> 최대 인원 (파티 인원 필터)
- IGDB games                -> IGDB 게임 이름 (이름 매칭용)

키는 .env에서 읽고, 키나 토큰이 든 값은 출력하지 않음.
  python collect/batch_static.py            # 전부
  python collect/batch_static.py soop steam # 일부만
"""
import csv, json, os, sys, time
from datetime import datetime, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "static")
TODAY = datetime.now(timezone.utc).strftime("%Y%m%d")


def log(m):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {m}", flush=True)


def load_env():
    env = {}
    for line in open(os.path.join(ROOT, ".env"), encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def save_csv(name, cols, rows):
    p = os.path.join(OUT, f"{name}_{TODAY}.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(cols); w.writerows(rows)
    log(f"  저장 {os.path.relpath(p, ROOT)} ({len(rows)}행)")


def soop(env):
    r = requests.get("https://openapi.sooplive.com/broad/category/list",
                     params={"client_id": env["SOOP_CLIENT_ID"]}, timeout=20)
    r.raise_for_status()
    js = json.loads(r.content.decode("utf-8"))
    rows = []
    for top in js.get("broad_category", []):
        rows.append([top["cate_no"], top["cate_name"], ""])
        for c in top.get("child", []) or []:
            rows.append([c["cate_no"], c["cate_name"], top["cate_no"]])
    save_csv("soop_categories", ["cate_no", "cate_name", "parent_cate_no"], rows)


def twitch_token(env):
    # 비밀값은 URL이 아니라 본문으로 보냄 (로그·예외 메시지에 남지 않게)
    r = requests.post("https://id.twitch.tv/oauth2/token",
                      data={"client_id": env["TWITCH_CLIENT_ID"], "client_secret": env["TWITCH_CLIENT_SECRET"],
                            "grant_type": "client_credentials"}, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"Twitch token http {r.status_code}")
    return r.json()["access_token"]


def twitch_top(env, tok, pages=20):
    hdr = {"Client-Id": env["TWITCH_CLIENT_ID"], "Authorization": f"Bearer {tok}"}
    rows, after = [], None
    for _ in range(pages):
        p = {"first": 100}
        if after: p["after"] = after
        r = requests.get("https://api.twitch.tv/helix/games/top", headers=hdr, params=p, timeout=20)
        r.raise_for_status()
        js = r.json()
        rows += [[g["id"], g["name"], g.get("igdb_id", "")] for g in js.get("data", [])]
        after = (js.get("pagination") or {}).get("cursor")
        if not after: break
        time.sleep(0.2)
    save_csv("twitch_top_games", ["twitch_game_id", "name", "igdb_id"], rows)


def steam_apps(env):
    rows, last = [], 0
    while True:
        r = requests.get("https://api.steampowered.com/IStoreService/GetAppList/v1/",
                         params={"key": env["STEAM_API_KEY"], "include_games": "true", "include_dlc": "false",
                                 "include_software": "false", "max_results": 50000, "last_appid": last}, timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"Steam GetAppList http {r.status_code}")
        resp = r.json().get("response", {})
        rows += [[a["appid"], a.get("name", ""), a.get("last_modified", "")] for a in resp.get("apps", [])]
        if not resp.get("have_more_results"): break
        last = resp["last_appid"]
        time.sleep(1.5)
    save_csv("steam_applist", ["app_id", "name", "last_modified"], rows)


def igdb_all(env, tok, endpoint, fields, where=None, cols=None, row=None):
    hdr = {"Client-ID": env["TWITCH_CLIENT_ID"], "Authorization": f"Bearer {tok}"}
    rows, last = [], 0
    while True:
        cond = f"id > {last}" + (f" & {where}" if where else "")
        body = f"fields id,{fields}; where {cond}; sort id asc; limit 500;"
        for attempt in range(5):
            r = requests.post(f"https://api.igdb.com/v4/{endpoint}", headers=hdr, data=body, timeout=30)
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1)); continue
            break
        if r.status_code != 200:
            raise RuntimeError(f"IGDB {endpoint} http {r.status_code}: {r.text[:200]}")
        batch = r.json()
        if not batch: break
        rows += [row(x) for x in batch]
        last = batch[-1]["id"]
        if len(rows) % 20000 < 500:
            log(f"  {endpoint} {len(rows)}행")
        time.sleep(0.3)  # IGDB 초당 4회
    save_csv(f"igdb_{endpoint}", cols, rows)


def igdb(env, tok):
    # 2025년 이후 IGDB는 category 대신 external_game_source 사용. Steam=1, Twitch=14
    try:
        igdb_all(env, tok, "external_games", "game,uid,external_game_source", "external_game_source = (1,14)",
                 ["id", "game", "uid", "source"], lambda x: [x["id"], x.get("game"), x.get("uid"), x.get("external_game_source")])
    except RuntimeError as e:
        log(f"  external_game_source 실패, category로 재시도 ({str(e)[:80]})")
        igdb_all(env, tok, "external_games", "game,uid,category", "category = (1,14)",
                 ["id", "game", "uid", "source"], lambda x: [x["id"], x.get("game"), x.get("uid"), x.get("category")])
    mm = ["onlinemax", "onlinecoopmax", "offlinemax", "offlinecoopmax", "lancoop", "onlinecoop", "offlinecoop",
          "campaigncoop", "splitscreen", "splitscreenonline"]
    igdb_all(env, tok, "multiplayer_modes", "game,platform," + ",".join(mm), None,
             ["id", "game", "platform"] + mm, lambda x: [x["id"], x.get("game"), x.get("platform")] + [x.get(k) for k in mm])
    igdb_all(env, tok, "games", "name,slug,first_release_date,game_modes", None,
             ["id", "name", "slug", "first_release_date", "game_modes"],
             lambda x: [x["id"], x.get("name"), x.get("slug"), x.get("first_release_date"),
                        "|".join(map(str, x.get("game_modes", [])))])


def main():
    os.makedirs(OUT, exist_ok=True)
    env = load_env()
    want = set(sys.argv[1:]) or {"soop", "twitch", "steam", "igdb"}
    tok = twitch_token(env) if want & {"twitch", "igdb"} else None
    for name, fn in [("soop", lambda: soop(env)), ("twitch", lambda: twitch_top(env, tok)),
                     ("steam", lambda: steam_apps(env)), ("igdb", lambda: igdb(env, tok))]:
        if name in want:
            log(f"{name} 시작")
            try:
                fn()
            except RuntimeError as e:  # 우리가 만든 메시지 (키 없음)
                log(f"{name} 실패: {e}")
            except Exception as e:  # requests 예외 문구에는 키가 든 URL이 섞일 수 있어 종류만 출력
                log(f"{name} 실패: {type(e).__name__}")
    log("완료")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
