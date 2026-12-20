"""단계별 건수 대조 (README 4.6). Airflow `raw_to_hdfs`가 매시 HDFS 올리기 뒤에 부른다. 결과는 Elasticsearch `pipeline-checks`.

한 시간 (한국 시각)마다, 원본마다 같은 줄이 단계마다 몇 개인지 센다:
  수집기 기록 (collection_log row_count) → 파일 줄 (data/live) → Kafka 메시지 (그 시간 polled_at) → HDFS /raw 줄
Flink → Elastic은 `game_stats`: Kafka `game-stats`의 (게임, 분) 수 → `game-stats-ts-*` 문서 수.
단계 사이 차이가 1%를 넘으면 ok=false. 일 배치의 /raw → /clean 건수는 load_game_daily가 `kind: daily`로 넣는다.

    python -m batch.pipeline_check              # 끝난 시간 중 최근 6시간
    python -m batch.pipeline_check --hours 48
"""

import argparse
import gzip
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("pipeline_check")
KST = timezone(timedelta(hours=9))
LIVE = Path(os.environ.get("LIVE_DIR", "/opt/partypick/data/live"))
MAPPING = Path(os.environ.get("ES_MAPPINGS", "/opt/partypick/es")) / "pipeline-checks.json"
INDEX, ALIAS = "pipeline-checks-v1", "pipeline-checks"
SOURCES = {  # 이름: (data/live 폴더들, collection_log source 앞부분, Kafka 토픽)
    "stream_viewers": (["stream_viewers/twitch", "stream_viewers/chzzk", "stream_viewers/soop"], "stream_viewers/",
                       "stream-viewers"),
    "player_counts": (["player_counts"], "player_counts/", "player-counts"),
    "prices": (["prices"], "prices", "prices"),
    "reviews": (["reviews"], "reviews", "reviews"),
    "chat_counts": (["chat_counts"], "chat_counts", "chat-counts"),
    "new_apps": (["new_apps"], "new_apps", "new-apps"),
}
TOLERANCE = 0.01
SETTLE = timedelta(minutes=15)


def hours_to_check(now, n):
    """끝나고 15분 지난 시간 중 최근 n개: [(한국 시작 시각)]"""
    last = (now - SETTLE).astimezone(KST).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    return [last - timedelta(hours=i) for i in range(n)]


def diff(a, b):
    """b가 a와 얼마나 다른가 (0~). a가 0이면 b도 0일 때만 0."""
    if a is None or b is None:
        return None
    if a == 0:
        return 0.0 if b == 0 else 1.0
    return abs(b - a) / a


def judge(counts):
    """counts {단계: 수} → (첫 단계 기준 차이들, ok). 모르는 단계 (None)는 빼고 본다."""
    stages = [k for k, v in counts.items() if v is not None]
    if not stages:
        return {}, None
    base = counts[stages[0]]
    diffs = {k: round(diff(base, counts[k]), 4) for k in stages[1:]}
    return diffs, all(d <= TOLERANCE for d in diffs.values())


def count_lines(data):
    return data.count(b"\n")


def log_rows(start, end):
    """collection_log에서 그 시간의 원본별 row_count 합."""
    out = {}   # 그 시간에 수집기가 한 번도 돌지 않은 원본은 빠진다
    f = LIVE / "collection_log.jsonl"
    if not f.exists():
        return out
    for line in f.read_text("utf-8").splitlines():
        try:
            r = json.loads(line)
            t = datetime.strptime(r["polled_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (ValueError, KeyError):
            continue
        if start <= t < end:
            for name, (_, prefix, _) in SOURCES.items():
                if r["source"] == prefix or (prefix.endswith("/") and r["source"].startswith(prefix)):
                    out[name] = out.get(name, 0) + int(r.get("row_count") or 0)
    return out


KEEP = timedelta(days=6, hours=12)   # Kafka 보관 7일보다 조금 짧게. 넘으면 앞쪽이 지워졌을 수 있어 모름 (None)


def _range(consumer, topic, start, end):
    """[(파티션, 처음 offset, 끝 offset)] polled_at (메시지 시각)이 [start, end)인 것."""
    from kafka import TopicPartition
    tps = [TopicPartition(topic, p) for p in consumer.partitions_for_topic(topic) or set()]
    if not tps:
        return []
    s = consumer.offsets_for_times({tp: int(start.timestamp() * 1000) for tp in tps})
    e = consumer.offsets_for_times({tp: int(end.timestamp() * 1000) for tp in tps})
    ends = consumer.end_offsets(tps)
    out = []
    for tp in tps:
        if s[tp] is None:   # 그 시각 뒤 메시지가 없음
            continue
        stop = e[tp].offset if e[tp] is not None else ends[tp]
        out.append((tp, s[tp].offset, stop))
    return out


def kafka_count(consumer, topic, start, end, now):
    if now - start > KEEP:
        return None
    return sum(stop - first for _, first, stop in _range(consumer, topic, start, end))


def game_stats_minutes(consumer, start, end, now):
    """Kafka game-stats에서 그 시간의 (게임, 분) 수 (적재기는 같은 게임 같은 분을 문서 하나로 넣음)."""
    if now - start > KEEP:
        return None
    keys = set()
    for tp, first, stop in _range(consumer, "game-stats", start, end):
        if stop <= first:
            continue
        consumer.assign([tp])
        consumer.seek(tp, first)
        done = False
        while not done:
            batch = consumer.poll(timeout_ms=3000, max_records=5000)
            if not batch:
                break
            for recs in batch.values():
                for r in recs:
                    if r.offset >= stop:
                        done = True
                        break
                    try:
                        d = json.loads(r.value)
                        keys.add((d["app_id"], d["updated_at"][:16]))
                    except (ValueError, KeyError, TypeError):
                        pass
    return len(keys)


def es_ts_count(es, start, end):
    r = es.count(index="game-stats-ts-*", ignore_unavailable=True, allow_no_indices=True,
                 query={"range": {"ts": {"gte": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "lt": end.strftime("%Y-%m-%dT%H:%M:%SZ")}}})
    return r["count"]


def ensure(es):
    if not es.indices.exists(index=INDEX):
        body = json.loads(MAPPING.read_text("utf-8"))
        es.indices.create(index=INDEX, settings=body["settings"], mappings=body["mappings"])
    else:   # 항목을 더한 뒤에도 그대로 맞춘다 (12/21 kind=quality)
        es.indices.put_mapping(index=INDEX, properties=json.loads(MAPPING.read_text("utf-8"))["mappings"]["properties"])
    if not es.indices.exists_alias(name=ALIAS, index=INDEX):
        es.indices.put_alias(index=INDEX, name=ALIAS)


def doc(kind, source, start_kst, counts, now, collected=True):
    """collected=False: 그 시간에 수집기가 돌지 않음 → 대조하지 않음 (ok=null, 0건과 구분)."""
    diffs, ok = judge(counts) if collected else ({}, None)
    return {"kind": kind, "source": source, "hour_at": start_kst.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "dt": start_kst.strftime("%Y-%m-%d"), "hour": start_kst.hour, **counts,
            "max_diff": max(diffs.values()) if diffs else None, "ok": ok, "collected": collected,
            "checked_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def run(hours=6, now=None):
    from elasticsearch import Elasticsearch, helpers
    from kafka import KafkaConsumer
    from batch.raw_to_hdfs import client, hdfs_path
    now = now or datetime.now(timezone.utc)
    es = Elasticsearch(os.environ.get("ES_URL", "http://elasticsearch:9200"), request_timeout=60)
    ensure(es)
    hdfs = client()
    consumer = KafkaConsumer(bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092"),
                             enable_auto_commit=False, consumer_timeout_ms=5000)
    docs = []
    try:
        for start in hours_to_check(now, hours):
            end = start + timedelta(hours=1)
            us, ue = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
            d, h = start.strftime("%Y-%m-%d"), start.strftime("%H")
            logged = log_rows(us, ue)
            for name, (folders, _, topic) in SOURCES.items():
                files = [LIVE / f / f"dt={d}" / f"hour={h}.jsonl" for f in folders]
                file_rows = sum(count_lines(f.read_bytes()) for f in files if f.exists())
                raw = 0
                for f in folders:
                    p = hdfs_path(f, d, h)
                    if hdfs.status(p, strict=False) is not None:
                        with hdfs.read(p) as r:
                            raw += count_lines(gzip.decompress(r.read()))
                counts = {"collector_rows": logged.get(name), "file_rows": file_rows,
                          "kafka_msgs": kafka_count(consumer, topic, us, ue, now), "hdfs_rows": raw}
                docs.append(doc("hourly", name, start, counts, now, collected=name in logged))
            ue_raw = 0   # user-events: 수집기 파일이 없어 Kafka → HDFS만 맞춰 본다 (12/20)
            p = hdfs_path("user_events", d, h)
            if hdfs.status(p, strict=False) is not None:
                with hdfs.read(p) as r:
                    ue_raw = count_lines(gzip.decompress(r.read()))
            docs.append(doc("hourly", "user_events", start,
                            {"kafka_msgs": kafka_count(consumer, "user-events", us, ue, now), "hdfs_rows": ue_raw}, now))
            counts = {"kafka_minutes": game_stats_minutes(consumer, us, ue, now), "es_docs": es_ts_count(es, us, ue)}
            docs.append(doc("hourly", "game_stats", start, counts, now))
    finally:
        consumer.close()
    actions = [{"_index": ALIAS, "_id": f"{x['kind']}-{x['source']}-{x['dt']}-{x['hour']:02d}", "_source": x}
               for x in docs]
    helpers.bulk(es, actions)
    bad = [f"{x['source']} {x['dt']} {x['hour']:02d}시" for x in docs if x["ok"] is False]
    log.info("수집기가 돌지 않은 칸 %d개", sum(1 for x in docs if not x["collected"]))
    log.info("건수 대조 %d건, 차이 1%% 넘음 %d건%s", len(docs), len(bad), f": {', '.join(bad[:5])}" if bad else "")
    return {"checked": len(docs), "bad": bad}


def quality_docs(counts, now):
    """Spark /checks/daily_clean의 quality → 가공이 빈 건수 문서 (kind=quality, 12/21). 예전 파일에는 없어서 빈 목록."""
    if not counts.get("quality"):
        return []
    from batch import quality as Q
    dt = counts["dt"]
    start = datetime.strptime(dt, "%Y-%m-%d").replace(tzinfo=KST).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return Q.docs(counts["quality"], dt, start, now.strftime("%Y-%m-%dT%H:%M:%SZ"))


def daily_doc(counts, now):
    """Spark /checks/daily_clean 한 줄 → /raw·/clean 대조 문서들."""
    dt = counts["dt"]
    start = datetime.strptime(dt, "%Y-%m-%d").replace(tzinfo=KST)
    out = []
    for name in ("stream_viewers", "player_counts", "prices"):
        c = {"hdfs_rows": counts.get(f"raw_{name}"), "clean_rows": counts.get(f"clean_{name}")}
        x = doc("daily", name, start, c, now)
        x["hour"] = None
        out.append(x)
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("elastic_transport", "kafka", "hdfs"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=6)
    run(ap.parse_args().hours)
