"""Kafka에만 있는 토픽을 HDFS /raw로 올린다 (README 3.7). 지금은 `user-events` → /raw/user_events (12/20).

user-events는 Django가 Kafka로 바로 보내서 수집기 파일이 없다. Kafka는 7일만 보관하므로, 최종 선택 기록 (추천 평가의
정답)을 오래 두려면 HDFS에 옮겨야 한다. Airflow `raw_to_hdfs` (매시 20분)와 `daily_batch`가 부른다.

- 나누는 기준은 Kafka 메시지 시각 (= 보낸 시각, 계약 ③의 "수집 시각")의 한국 날짜·시각. 한 줄 = Kafka 메시지 그대로
- /raw/user_events/dt=YYYY-MM-DD/hour=HH/part-0.jsonl.gz. 그 시간의 메시지를 모두 다시 읽어 같은 경로에 덮어쓰므로
  다시 돌려도 중복이 생기지 않는다. 메시지가 없는 시간은 파일을 만들지 않는다
- 끝나고 15분 지난 시간만. 최근 3시간은 매번 다시, 그보다 오래된 시간은 HDFS에 없을 때만 (Kafka 보관 안, 6일 반까지)

    python -m batch.kafka_to_hdfs
"""

import logging
import os
from datetime import datetime, timedelta, timezone

from batch.raw_to_hdfs import KST, RECENT, SETTLE, gz, hdfs_path

log = logging.getLogger("kafka_to_hdfs")
TOPICS = {"user_events": "user-events"}   # /raw 아래 이름: Kafka 토픽
KEEP = timedelta(days=6, hours=12)        # Kafka 보관 7일보다 조금 짧게


def hours(now):
    """끝나고 15분 지난 한국 시각의 시간들 (오래된 것부터), 지금부터 KEEP 안."""
    last = (now - SETTLE).astimezone(KST).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    first = (now - KEEP).astimezone(KST).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    out, h = [], first
    while h <= last:
        out.append(h)
        h += timedelta(hours=1)
    return out


def ranges(consumer, topic, start, end):
    """[(파티션, 처음 offset, 끝 offset)] 메시지 시각이 [start, end)인 것."""
    from kafka import TopicPartition
    tps = [TopicPartition(topic, p) for p in sorted(consumer.partitions_for_topic(topic) or set())]
    if not tps:
        return []
    s = consumer.offsets_for_times({tp: int(start.timestamp() * 1000) for tp in tps})
    e = consumer.offsets_for_times({tp: int(end.timestamp() * 1000) for tp in tps})
    ends = consumer.end_offsets(tps)
    out = []
    for tp in tps:
        if s[tp] is None:
            continue
        stop = e[tp].offset if e[tp] is not None else ends[tp]
        if stop > s[tp].offset:
            out.append((tp, s[tp].offset, stop))
    return out


def read(consumer, topic, start, end):
    """메시지 값들 (파티션, offset 순)."""
    lines = []
    for tp, first, stop in ranges(consumer, topic, start, end):
        consumer.assign([tp])
        consumer.seek(tp, first)
        pos = first
        while pos < stop:
            batch = consumer.poll(timeout_ms=5000, max_records=5000)
            if not batch:
                raise RuntimeError(f"{topic} {tp.partition}: {pos}~{stop}를 다 읽지 못함")
            for recs in batch.values():
                for r in recs:
                    if r.offset >= stop:
                        pos = stop
                        break
                    lines.append(r.value)
                    pos = r.offset + 1
    return lines


def make_consumer():
    from kafka import KafkaConsumer
    return KafkaConsumer(bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092"),
                         enable_auto_commit=False, consumer_timeout_ms=5000)


def run(now=None, hdfs=None, consumer=None):
    from batch.raw_to_hdfs import client
    now = now or datetime.now(timezone.utc)
    hdfs = hdfs or client()
    own = consumer is None
    consumer = consumer or make_consumer()
    files = rows = 0
    try:
        for source, topic in TOPICS.items():
            todo = hours(now)
            if not todo or not ranges(consumer, topic, todo[0], todo[-1] + timedelta(hours=1)):
                continue   # 보관 기간 안에 메시지가 하나도 없음
            for start in todo:
                end = start + timedelta(hours=1)
                d, h = start.strftime("%Y-%m-%d"), start.strftime("%H")
                path = hdfs_path(source, d, h)
                recent = now - end.astimezone(timezone.utc) < RECENT + SETTLE
                if not recent and hdfs.status(path, strict=False) is not None:
                    continue
                lines = read(consumer, topic, start, end)
                if not lines:
                    continue
                data, n = gz(b"\n".join(lines) + b"\n")
                hdfs.write(path, data=data, overwrite=True)
                files, rows = files + 1, rows + n
    finally:
        if own:
            consumer.close()
    log.info("Kafka → HDFS /raw: 파일 %d개, %d줄", files, rows)
    return {"files": files, "rows": rows}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("kafka").setLevel(logging.WARNING)
    run()
