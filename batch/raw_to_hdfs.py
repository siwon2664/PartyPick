"""수집기 파일을 HDFS /raw로 올린다 (README 3.7). Airflow `raw_to_hdfs` (매시 20분)와 `daily_batch`가 부른다.

- 수집기는 data/live/{source}/dt=YYYY-MM-DD/hour=HH.jsonl (한국 날짜·시각)에 쓴다. 한 줄 = Kafka 메시지 그대로
- /raw/{source}/dt=YYYY-MM-DD/hour=HH/part-0.jsonl.gz 로 gzip해서 올린다. 같은 시간 파일은 같은 경로에 덮어써서
  다시 돌려도 중복이 생기지 않는다 (원본 파일 하나 = HDFS 파일 하나)
- 끝난 시간 (시간이 끝나고 15분 뒤)만 올린다. 바퀴가 시간 경계를 넘겨 늦게 쓰는 경우를 위해 최근 3시간은 매번 다시 올린다
- collection_log.jsonl (수집 구간 기록)은 polled_at의 한국 날짜·시각으로 나눠 /raw/collection_log/ 아래에 둔다

    python -m batch.raw_to_hdfs            # 매시: 아직 없는 시간 + 최근 3시간
    python -m batch.raw_to_hdfs --dt 2026-12-19   # 그날 전부 다시
"""

import argparse
import gzip
import json
import logging
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("raw_to_hdfs")
logging.getLogger("hdfs").setLevel(logging.WARNING)   # 파일마다 찍는 INFO를 줄임
KST = timezone(timedelta(hours=9))
LIVE = Path(os.environ.get("LIVE_DIR", "/opt/partypick/data/live"))
SOURCES = ["stream_viewers/twitch", "stream_viewers/chzzk", "stream_viewers/soop", "player_counts", "prices", "reviews",
           "chat_counts", "new_apps"]
LOG_SOURCE = "collection_log"
SETTLE = timedelta(minutes=15)   # 시간이 끝나고 이만큼 지나야 올린다
RECENT = timedelta(hours=3)      # 이 안에 끝난 시간은 매번 다시 올린다
HOUR_FILE = re.compile(r"^hour=(\d{2})\.jsonl$")


def hour_end(dt, hour):
    """한국 날짜·시각 (dt, hour)이 끝나는 UTC 시각."""
    start = datetime.strptime(f"{dt} {hour}", "%Y-%m-%d %H").replace(tzinfo=KST)
    return (start + timedelta(hours=1)).astimezone(timezone.utc)


def hdfs_path(source, dt, hour):
    return f"/raw/{source}/dt={dt}/hour={hour}/part-0.jsonl.gz"


def local_hours(live, source):
    """[(dt, hour, 파일)]"""
    out = []
    for d in sorted((live / source).glob("dt=*")):
        for f in sorted(d.iterdir()):
            m = HOUR_FILE.match(f.name)
            if m:
                out.append((d.name[3:], m.group(1), f))
    return out


def split_log(lines):
    """collection_log 줄을 polled_at의 (한국 날짜, 시각)으로 나눈다."""
    out = defaultdict(list)
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            t = datetime.strptime(json.loads(line)["polled_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (ValueError, KeyError, TypeError):
            log.warning("collection_log 줄을 읽지 못함 (건너뜀)")
            continue
        k = t.astimezone(KST)
        out[(k.strftime("%Y-%m-%d"), k.strftime("%H"))].append(line)
    return out


def decide(dt, hour, now, only_dt=None):
    """"skip" (아직 안 끝남·다른 날), "upload" (늘 올림), "if_missing" (HDFS에 없을 때만).
    only_dt를 주면 그날 끝난 시간은 모두 다시 올린다."""
    end = hour_end(dt, hour)
    if now < end + SETTLE:
        return "skip"
    if only_dt is not None:
        return "upload" if dt == only_dt else "skip"
    return "upload" if now - end < RECENT + SETTLE else "if_missing"


def gz(lines_or_bytes):
    data = lines_or_bytes if isinstance(lines_or_bytes, bytes) else ("\n".join(lines_or_bytes) + "\n").encode("utf-8")
    return gzip.compress(data, compresslevel=6), data.count(b"\n")


def client():
    from hdfs import InsecureClient
    return InsecureClient(os.environ.get("WEBHDFS_URL", "http://namenode:9870"), user="airflow")


def run(dt=None, hdfs=None, now=None, live=LIVE):
    """올린 파일 수와 줄 수를 돌려준다."""
    hdfs = hdfs or client()
    now = now or datetime.now(timezone.utc)
    files = rows = 0

    def put(d, h, path, payload):
        nonlocal files, rows
        how = decide(d, h, now, dt)
        if how == "skip" or (how == "if_missing" and hdfs.status(path, strict=False) is not None):
            return
        data, n = gz(payload() if callable(payload) else payload)
        hdfs.write(path, data=data, overwrite=True)
        files += 1
        rows += n

    for source in SOURCES:
        for d, h, f in local_hours(live, source):
            put(d, h, hdfs_path(source, d, h), f.read_bytes)
    logf = live / "collection_log.jsonl"
    if logf.exists():
        for (d, h), lines in sorted(split_log(logf.read_text("utf-8").splitlines()).items()):
            put(d, h, hdfs_path(LOG_SOURCE, d, h), lines)
    log.info("HDFS /raw에 올림: 파일 %d개, %d줄%s", files, rows, f" ({dt})" if dt else "")
    return {"files": files, "rows": rows}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dt", help="이 한국 날짜를 모두 다시 올림 (YYYY-MM-DD)")
    run(ap.parse_args().dt)
