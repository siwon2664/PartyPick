"""Kafka `game-stats` → Elasticsearch `game-stats` (최신 한 장)과 `game-stats-ts-YYYY.MM.DD` (1분마다 한 장).

docker compose의 `game-stats-loader`로 돈다. Flink Elasticsearch 커넥터가 Flink 2.2용으로 없어서
파이썬으로 넣는다 (인수인계 B 4절).

- 넣는 데 성공한 뒤에만 Kafka 위치를 기록한다. 같은 메시지가 다시 와도 같은 문서를 덮어써서 결과가 같다
- `game-stats`는 `_update + doc_as_upsert` (계약 ②). 이 작업이 만들지 않는 항목 (chat_per_min 등)은 건드리지 않는다
- 10분마다: 24시간 갱신이 없는 문서를 `status = stale`로. 하루마다: 30일 지난 `game-stats-ts-*` 색인을 지운다
"""

import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from elasticsearch import Elasticsearch, helpers
from kafka import KafkaConsumer

ES_URL = os.environ.get("ES_URL", "http://elasticsearch:9200")
KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
MAPPINGS = Path(os.environ.get("ES_MAPPINGS", "/opt/partypick/es"))
INDEX, ALIAS, TS_PREFIX = "game-stats-v1", "game-stats", "game-stats-ts-"
KST = timezone(timedelta(hours=9))
TS_FIELDS = ("app_id", "viewers", "viewers_now", "viewer_ratio", "viewer_ratios", "players_now", "player_ratio",
             "status", "baseline", "updated_at")
log = logging.getLogger("game_stats_loader")


def parse(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def actions_for(doc):
    """메시지 하나 → 최신 문서 갱신 + 1분 문서."""
    at = parse(doc["updated_at"])
    minute = at.replace(second=0)
    ts = {k: doc.get(k) for k in TS_FIELDS}
    ts["ts"] = minute.strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"_op_type": "update", "_index": ALIAS, "_id": str(doc["app_id"]), "doc": doc, "doc_as_upsert": True},
        {"_op_type": "index", "_index": TS_PREFIX + at.astimezone(KST).strftime("%Y.%m.%d"),
         "_id": f"{doc['app_id']}-{minute.strftime('%Y%m%d%H%M')}", "_source": ts},
    ]


def latest_only(docs):
    """한 묶음 안에서 같은 게임 같은 분은 마지막 것만 (같은 문서를 한 bulk에서 여러 번 고치지 않게)."""
    out = {}
    for d in docs:
        out[(d["app_id"], d["updated_at"][:16])] = d
    return list(out.values())


def ensure(es):
    if not es.indices.exists(index=INDEX):
        body = json.loads((MAPPINGS / "game-stats.json").read_text("utf-8"))
        es.indices.create(index=INDEX, settings=body["settings"], mappings=body["mappings"])
    if not es.indices.exists_alias(name=ALIAS, index=INDEX):
        es.indices.put_alias(index=INDEX, name=ALIAS)
    tpl = json.loads((MAPPINGS / "game-stats-ts.json").read_text("utf-8"))
    es.indices.put_index_template(name="game-stats-ts", **tpl)


def mark_stale(es):
    r = es.update_by_query(index=ALIAS, conflicts="proceed", refresh=True, body={
        "query": {"bool": {"filter": [{"range": {"updated_at": {"lt": "now-24h"}}}],
                           "must_not": [{"term": {"status": "stale"}}]}},
        "script": {"source": "ctx._source.status = 'stale'", "lang": "painless"}})
    if r.get("updated"):
        log.info("stale %d건", r["updated"])


def drop_old_ts(es, days=30):
    cut = (datetime.now(KST) - timedelta(days=days)).strftime("%Y.%m.%d")
    for name in es.indices.get(index=TS_PREFIX + "*", expand_wildcards="open"):
        if name[len(TS_PREFIX):] < cut:
            es.indices.delete(index=name)
            log.info("지움 %s", name)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("elastic_transport").setLevel(logging.WARNING)  # bulk 한 번마다 찍히는 줄을 끔
    es = Elasticsearch(ES_URL, request_timeout=60)
    while True:
        try:
            ensure(es)
            break
        except Exception as e:
            log.warning("Elasticsearch 준비 안 됨: %s", type(e).__name__)
            time.sleep(10)
    consumer = KafkaConsumer("game-stats", bootstrap_servers=KAFKA, group_id="game-stats-loader",
                             auto_offset_reset="earliest", enable_auto_commit=False, max_poll_records=5000)
    stale_at = drop_at = 0
    while True:
        batch = consumer.poll(timeout_ms=1000)
        docs = []
        for records in batch.values():
            for r in records:
                try:
                    docs.append(json.loads(r.value))
                except ValueError:
                    log.warning("깨진 메시지 건너뜀 (partition %s offset %s)", r.partition, r.offset)
        if docs:
            actions = [a for d in latest_only(docs) for a in actions_for(d)]
            while True:
                try:
                    ok, errors = helpers.bulk(es, actions, raise_on_error=False)
                    break
                except Exception as e:  # Elasticsearch가 잠깐 안 되면 기다렸다 같은 묶음을 다시
                    log.warning("넣기 실패, 다시: %s", type(e).__name__)
                    time.sleep(10)
            if errors:
                log.warning("실패 %d건 (첫 오류 종류: %s)", len(errors), next(iter(errors[0].values())).get("error", {}).get("type"))
            consumer.commit()
            log.info("메시지 %d → 문서 %d", len(docs), ok)
        now = time.time()
        if now - stale_at >= 600:
            try:
                mark_stale(es)
            except Exception as e:
                log.warning("stale 표시 실패: %s", type(e).__name__)
            stale_at = now
        if now - drop_at >= 86400:
            try:
                drop_old_ts(es)
            except Exception as e:
                log.warning("옛 색인 지우기 실패: %s", type(e).__name__)
            drop_at = now


if __name__ == "__main__":
    sys.exit(main())
