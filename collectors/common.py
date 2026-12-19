"""수집기가 함께 쓰는 것: .env 읽기, 시각 바꾸기, 재시도 요청, 파일 저장, 수집 기록.

키와 토큰은 로그에 남기지 않는다. SOOP는 키가 주소에 들어가므로 오류는 종류와 상태 코드만 남긴다.
"""

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "data" / "live"
UTC = timezone.utc
KST = timezone(timedelta(hours=9))

log = logging.getLogger("collectors")
_write_lock = threading.Lock()


def load_env(path=ROOT / ".env"):
    env = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


def setup_logging(name):
    """data/live/logs/{name}.log 와 화면(있으면)에 남긴다."""
    (LIVE / "logs").mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s")
    fh = RotatingFileHandler(LIVE / "logs" / f"{name}.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    import sys
    if sys.stdout is not None:  # pythonw로 켜면 화면이 없다
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    log.setLevel(logging.INFO)


# ---------- 시각 ----------

def iso_utc(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def kst_naive_to_utc(text):
    """'2026-12-19 15:42:53' (시간대 없는 한국 시각) → '2026-12-19T06:42:53Z'. 못 읽으면 None."""
    if not text:
        return None
    try:
        return iso_utc(datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST))
    except ValueError:
        return None


def next_tick(now, every_sec, offset_sec=0):
    """now 다음에 오는 (every_sec 배수 + offset_sec) 시각 (UTC 기준). 매일 05:00 KST = (86400, 72000)."""
    ts = int(now.timestamp()) - offset_sec
    return datetime.fromtimestamp((ts // every_sec + 1) * every_sec + offset_sec, UTC)


def to_int(value):
    """'28,269' 같은 문자열도 숫자로. 못 바꾸면 None (0과 구분한다)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).replace(",", "").strip())
    except ValueError:
        return None


def to_str(value):
    """빈 값은 None, 나머지는 문자열 그대로 (SOOP '00040297'의 앞 0을 지킨다)."""
    if value is None:
        return None
    s = str(value)
    return s if s.strip() else None


# ---------- 요청 ----------

class FetchError(Exception):
    """주소와 키가 빠진 오류. 메시지는 '종류' 또는 'http 상태 코드'만."""


def safe_error(exc):
    if isinstance(exc, FetchError):
        return str(exc)
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"http {exc.response.status_code}"
    return type(exc).__name__


def request_json(session, method, url, *, tries=4, timeout=20, **kw):
    """429·5xx·연결 오류는 잠깐 쉬고 다시. 그 밖의 실패는 FetchError (주소·키 없이)."""
    for attempt in range(tries):
        try:
            r = session.request(method, url, timeout=timeout, **kw)
        except requests.RequestException as e:
            err = FetchError(type(e).__name__)
        else:
            if r.status_code == 200:
                try:
                    return json.loads(r.content.decode("utf-8"))
                except ValueError:
                    err = FetchError("bad json")
            else:
                err = FetchError(f"http {r.status_code}")
                err.status = r.status_code
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise err
                wait = _retry_after(r)
                if wait is not None and attempt < tries - 1:
                    time.sleep(wait)
                    continue
        if attempt < tries - 1:
            time.sleep(2 ** (attempt + 1))
    raise err


def _retry_after(r):
    """Retry-After 또는 Twitch Ratelimit-Reset 을 읽는다 (최대 60초)."""
    try:
        if "Retry-After" in r.headers:
            return min(float(r.headers["Retry-After"]), 60)
        if "Ratelimit-Reset" in r.headers:
            return min(max(float(r.headers["Ratelimit-Reset"]) - time.time(), 1), 60)
    except ValueError:
        pass
    return None


# ---------- 저장 ----------

def partition_path(source, polled_at):
    """data/live/{source}/dt=YYYY-MM-DD/hour=HH.jsonl (날짜와 시는 한국 시각)."""
    k = polled_at.astimezone(KST)
    return LIVE / source / f"dt={k:%Y-%m-%d}" / f"hour={k:%H}.jsonl"


def append_jsonl(path, rows):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows)
    with _write_lock, open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(text)


def write_collection_log(source, polled_at, status, row_count):
    append_jsonl(LIVE / "collection_log.jsonl",
                 [{"source": source, "polled_at": iso_utc(polled_at), "status": status, "row_count": row_count}])


# ---------- 한 바퀴와 반복 ----------

def run_cycle(source, polled_at, fetch, clean=None, raw_source=None):
    """fetch(polled_at 문자열, rows)가 rows에 줄을 채운다. 받은 만큼 저장하고 수집 기록을 남긴다.

    fetch가 중간에 실패해도 그때까지 받은 줄은 남긴다 → partial. 하나도 못 받으면 fail.
    raw_source: 파일을 둘 곳이 source와 다를 때 (동접은 단계별 기록, 파일은 한 곳).
    """
    stamp = iso_utc(polled_at)
    started = time.monotonic()
    collected, error = [], None
    try:
        fetch(stamp, collected)
    except Exception as e:  # 한 곳이 실패해도 다른 곳과 다음 바퀴는 계속 돈다
        error = safe_error(e)
    rows = clean(collected) if clean else collected
    append_jsonl(partition_path(raw_source or source, polled_at), rows)
    status = "ok" if error is None and rows else ("partial" if rows else "fail")
    write_collection_log(source, polled_at, status, len(rows))
    log.info("%s %s %s %d줄 %.1f초%s", source, stamp, status, len(rows), time.monotonic() - started,
             f" ({error})" if error else "")
    return status, rows


def loop(name, every_sec, job, stop, offset_sec=0):
    """정해진 시각마다 job(tick). 늦어서 지난 시각은 건너뛰고 다음 시각을 기다린다."""
    while not stop.is_set():
        tick = next_tick(datetime.now(UTC), every_sec, offset_sec)
        if stop.wait(max(0.0, (tick - datetime.now(UTC)).total_seconds())):
            break
        try:
            job(tick)
        except Exception as e:  # 저장 실패 등. 멈추지 않고 다음 바퀴로
            log.error("%s %s 바퀴 오류: %s", name, iso_utc(tick), safe_error(e))


def single_instance(name):
    """같은 수집기가 두 번 켜지면 줄이 두 배가 된다. 잠금 파일로 막는다. 이미 켜져 있으면 None."""
    LIVE.mkdir(parents=True, exist_ok=True)
    f = open(LIVE / f"{name}.lock", "a+")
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


def run_forever(threads, stop):
    """스레드가 도는 동안 기다린다. Ctrl+C면 stop을 켜고 멈춘다."""
    for t in threads:
        t.start()
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(1)
    except KeyboardInterrupt:
        stop.set()
        log.info("멈춤")
