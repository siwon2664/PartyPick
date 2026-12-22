"""Kafka `game-stats` → Elasticsearch `game-stats` (최신 한 장)과 `game-stats-ts-YYYY.MM.DD` (1분마다 한 장).

docker compose의 `game-stats-loader`로 돈다. Flink Elasticsearch 커넥터가 Flink 2.2용으로 없어서
파이썬으로 넣는다 (인수인계 B 4절).

- 넣는 데 성공한 뒤에만 Kafka 위치를 기록한다. 같은 메시지가 다시 와도 같은 문서를 덮어써서 결과가 같다
- `game-stats`는 `_update + doc_as_upsert` (계약 ②). 이 작업이 만들지 않는 항목 (chat_per_min 등)은 건드리지 않는다
- 10분마다: 24시간 갱신이 없는 문서를 `status = stale`로. 하루마다: 30일 지난 `game-stats-ts-*` 색인을 지운다

Kafka `game-prices` (Flink 작업 prices)도 넣는다
- `games`의 B (Flink) 필드 `price_krw, discount_pct, price_updated_at`만 `_update` (계약 ②). 가격을 모르면 (null) 건드리지
  않는다 (수집 실패 → 이전 가격 유지, README 4.9)
- `sale_started`면 `alerts`에 `sale_start` 문서 (id `app_id-sale_start-한국날짜`). 7일 지난 알림은 1시간마다 지운다

12/20: 15분 동안 메시지가 하나도 없으면 끝낸다 (Kafka가 다시 켜진 뒤 붙지 못하고 멈추는 일이 있었음). docker의
restart가 다시 켠다. 채팅 수가 1분마다 오므로 보통은 15분 동안 조용할 일이 없다

12/20: 문서에 게임 이름 `name` (games 색인의 name)을 같이 넣는다 (Kibana에서 번호 대신 이름을 보려고)

Kafka `game-reviews` (Flink 흐름 reviews, 12/20)도 넣는다
- `game-stats`의 `recent_positive_ratio, recent_reviews_30d, reviews_updated_at`만 `_update` (upsert 안 함: 방송·동접이 없는
  게임 문서를 리뷰만으로 만들지 않는다. 문서가 아직 없으면 건너뛰고, 하루 뒤 다시 온다)

Kafka `game-picks` (Flink 흐름 picks, 12/20)도 넣는다
- `game-stats`의 `final_picks_7d, picks_updated_at`과 `name`만 고친다. 홈 "많이 고르는 게임"에 나와야 하므로 방송·동접이 없는 게임도
  문서를 만든다 (upsert. 그런 문서에는 status, updated_at이 없다)

Kafka `game-chat` (Flink 흐름 chat, 12/20)도 넣는다
- `game-stats`의 `chat_per_min, chat_channels, chat_minute`만 `_update` (upsert 안 함, 문서가 없으면 건너뜀).
  지켜보는 채널이 없어지면 `chat_per_min`을 null로 고친다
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
GAMES, ALERTS_INDEX, ALERTS = "games", "alerts-v1", "alerts"
LATER = ("chat_per_min", "recent_positive_ratio", "final_picks_7d")  # 다른 계산이 채울 항목: null이면 색인 값을 덮지 않음
TOPICS = ("game-stats", "game-prices", "live-streams", "game-reviews", "game-picks", "game-chat")
REVIEW_FIELDS = ("recent_positive_ratio", "recent_reviews_30d", "reviews_updated_at")
PICK_FIELDS = ("final_picks_7d", "picks_updated_at")
CHAT_FIELDS = ("chat_per_min", "chat_channels", "chat_minute")
LIVE_INDEX, LIVE = "live-streams-v1", "live-streams"
LIVE_KEEP = "now-10m"     # 이보다 오래 안 보인 방송은 끝난 것 (README 3.6)
KST = timezone(timedelta(hours=9))
STALL_SEC = 900        # 이만큼 메시지가 없으면 끝내고 다시 켜지게 한다
TS_FIELDS = ("app_id", "viewers", "viewers_now", "viewer_ratio", "viewer_ratios", "players_now", "player_ratio",
             "status", "baseline", "updated_at")
log = logging.getLogger("game_stats_loader")


def parse(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class Names:
    """app_id → games 색인의 name (한 번 찾은 것은 기억). 못 찾으면 None."""

    def __init__(self, es):
        self.es, self.cache = es, {}

    def fill(self, ids):
        miss = sorted({int(i) for i in ids} - set(self.cache))
        for i in range(0, len(miss), 1000):
            chunk = miss[i:i + 1000]
            try:
                r = self.es.mget(index=GAMES, ids=[str(a) for a in chunk], source=["name"])
            except Exception as e:  # 이름은 없어도 된다
                log.warning("게임 이름 찾기 실패: %s", type(e).__name__)
                return
            for d in r["docs"]:
                self.cache[int(d["_id"])] = (d.get("_source") or {}).get("name") if d.get("found") else None

    def get(self, app_id):
        return self.cache.get(int(app_id))


def actions_for(doc, name=None):
    """메시지 하나 → 최신 문서 갱신 + 1분 문서."""
    at = parse(doc["updated_at"])
    minute = at.replace(second=0)
    ts = {k: doc.get(k) for k in TS_FIELDS}
    ts["ts"] = minute.strftime("%Y-%m-%dT%H:%M:%SZ")
    ts["name"] = name
    latest = {k: v for k, v in doc.items() if not (k in LATER and v is None) and k != "surge_started"}
    if name:
        latest["name"] = name
    out = [
        {"_op_type": "update", "_index": ALIAS, "_id": str(doc["app_id"]), "doc": latest, "doc_as_upsert": True},
        {"_op_type": "index", "_index": TS_PREFIX + at.astimezone(KST).strftime("%Y.%m.%d"),
         "_id": f"{doc['app_id']}-{minute.strftime('%Y%m%d%H%M')}", "_source": ts},
    ]
    if doc.get("surge_started"):
        out.append({"_op_type": "index", "_index": ALERTS,
                    "_id": f"{doc['app_id']}-surge-{at.astimezone(KST).strftime('%Y%m%d')}",
                    "_source": {"app_id": doc["app_id"], "name": name, "type": "surge", "value": doc.get("viewer_ratio"),
                                "detected_at": doc["updated_at"], "viewers_now": doc.get("viewers_now"),
                                "players_now": doc.get("players_now"), "player_ratio": doc.get("player_ratio")}})
    return out


def live_actions(docs):
    """live-streams 메시지 → 방송마다 가장 늦은 것만 문서로 (id platform:stream_id)."""
    latest = {}
    for d in docs:
        key = f"{d['platform']}:{d['stream_id']}"
        if key not in latest or (d.get("polled_at") or "") >= (latest[key].get("polled_at") or ""):
            latest[key] = d
    return [{"_op_type": "index", "_index": LIVE, "_id": k, "_source": d} for k, d in latest.items()]


def drop_ended_streams(es):
    r = es.delete_by_query(index=LIVE, conflicts="proceed", query={"range": {"polled_at": {"lt": LIVE_KEEP}}})
    return r.get("deleted", 0)


def price_actions(doc, name=None):
    """game-prices 메시지 하나 → games 가격 갱신 (+ 할인 시작 알림)."""
    out = []
    if doc.get("price_krw") is not None:
        out.append({"_op_type": "update", "_index": GAMES, "_id": str(doc["app_id"]),
                    "doc": {"price_krw": doc["price_krw"], "discount_pct": doc.get("discount_pct"),
                            "price_updated_at": doc["price_updated_at"],
                            # 12/22 더함: 할인 전 가격과 할인이 끝나는 시각 (할인 중이 아니면 null로 지움).
                            # 할인 시작 알림은 수집 뒤에 시작한 할인만 있어서, 이미 할인 중이던 게임도 끝나는 날을 알 수 있게
                            "initial_krw": doc.get("initial_krw"), "discount_end_at": doc.get("discount_end_at")}})
    if doc.get("sale_started"):
        day = parse(doc["price_updated_at"]).astimezone(KST).strftime("%Y%m%d")
        out.append({"_op_type": "index", "_index": ALERTS, "_id": f"{doc['app_id']}-sale_start-{day}",
                    "_source": {"app_id": doc["app_id"], "name": name, "type": "sale_start", "value": doc.get("discount_pct"),
                                "detected_at": doc["price_updated_at"], "price_krw": doc.get("price_krw"),
                                "initial_krw": doc.get("initial_krw"), "discount_end_at": doc.get("discount_end_at")}})
    return out


def review_actions(docs):
    """game-reviews 메시지 → game-stats 최근 평판 갱신. 한 묶음 안에서 게임마다 가장 늦은 것만."""
    latest = {}
    for d in docs:
        if d["app_id"] not in latest or d["reviews_updated_at"] >= latest[d["app_id"]]["reviews_updated_at"]:
            latest[d["app_id"]] = d
    return [{"_op_type": "update", "_index": ALIAS, "_id": str(a), "doc": {k: d.get(k) for k in REVIEW_FIELDS}}
            for a, d in latest.items()]


def pick_actions(docs, names=None):
    """game-picks 메시지 → game-stats 최종 선택 수 갱신 (문서가 없으면 만듦). 한 묶음 안에서 게임마다 가장 늦은 것만."""
    latest = {}
    for d in docs:
        if d["app_id"] not in latest or d["picks_updated_at"] >= latest[d["app_id"]]["picks_updated_at"]:
            latest[d["app_id"]] = d
    out = []
    for a, d in latest.items():
        doc = {k: d.get(k) for k in PICK_FIELDS}
        name = names.get(a) if names else None
        if name:
            doc["name"] = name
        out.append({"_op_type": "update", "_index": ALIAS, "_id": str(a), "doc": doc, "doc_as_upsert": True})
    return out


def chat_actions(docs):
    """game-chat 메시지 → game-stats 분당 채팅 갱신 (null도 그대로 씀). 한 묶음 안에서 게임마다 마지막 것만."""
    latest = {}
    for d in docs:
        if d["app_id"] not in latest or d["chat_minute"] >= latest[d["app_id"]]["chat_minute"]:
            latest[d["app_id"]] = d
    return [{"_op_type": "update", "_index": ALIAS, "_id": str(a), "doc": {k: d.get(k) for k in CHAT_FIELDS}}
            for a, d in latest.items()]


def real_errors(errors):
    """문서가 없어 못 고친 최근 평판·채팅 (404)은 오류로 치지 않는다."""
    return [e for e in errors if next(iter(e.values())).get("status") != 404]


def latest_prices(docs):
    """한 묶음 안에서 게임마다 가장 늦은 가격만. 할인 시작은 하나라도 있으면 남긴다."""
    out = {}
    for d in docs:
        keep = out.get(d["app_id"])
        if keep is None or d["price_updated_at"] >= keep["price_updated_at"]:
            out[d["app_id"]] = d
    starts = [d for d in docs if d.get("sale_started")]
    return list(out.values()) + [d for d in starts if out[d["app_id"]] is not d]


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
    if not es.indices.exists(index=ALERTS_INDEX):
        body = json.loads((MAPPINGS / "alerts.json").read_text("utf-8"))
        es.indices.create(index=ALERTS_INDEX, settings=body["settings"], mappings=body["mappings"])
    if not es.indices.exists_alias(name=ALERTS, index=ALERTS_INDEX):
        es.indices.put_alias(index=ALERTS_INDEX, name=ALERTS)
    if not es.indices.exists(index=LIVE_INDEX):
        body = json.loads((MAPPINGS / "live-streams.json").read_text("utf-8"))
        es.indices.create(index=LIVE_INDEX, settings=body["settings"], mappings=body["mappings"])
    if not es.indices.exists_alias(name=LIVE, index=LIVE_INDEX):
        es.indices.put_alias(index=LIVE_INDEX, name=LIVE)


def drop_old_alerts(es, days=7):
    r = es.delete_by_query(index=ALERTS, conflicts="proceed",
                           query={"range": {"detected_at": {"lt": f"now-{days}d"}}})
    if r.get("deleted"):
        log.info("알림 지움 %d건", r["deleted"])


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
    names = Names(es)
    consumer = KafkaConsumer(*TOPICS, bootstrap_servers=KAFKA, group_id="game-stats-loader",
                             auto_offset_reset="earliest", enable_auto_commit=False, max_poll_records=5000)
    stale_at = drop_at = alerts_at = live_at = 0
    heard_at = time.time()
    while True:
        batch = consumer.poll(timeout_ms=1000)
        docs, prices, live, revs, picks, chats = [], [], [], [], [], []
        for records in batch.values():
            for r in records:
                try:
                    {"game-prices": prices, "live-streams": live, "game-reviews": revs,
                     "game-picks": picks, "game-chat": chats}.get(r.topic, docs).append(json.loads(r.value))
                except ValueError:
                    log.warning("깨진 메시지 건너뜀 (%s partition %s offset %s)", r.topic, r.partition, r.offset)
        if batch:
            heard_at = time.time()
        elif time.time() - heard_at > STALL_SEC:
            log.error("%d초 동안 메시지가 없어 끝냄 (docker가 다시 켬)", STALL_SEC)
            return 1
        if docs or prices or live or revs or picks or chats:
            names.fill([d["app_id"] for d in docs + picks] + [d["app_id"] for d in prices if d.get("sale_started")])
            actions = [a for d in latest_only(docs) for a in actions_for(d, names.get(d["app_id"]))]
            actions += [a for d in latest_prices(prices)
                        for a in price_actions(d, names.get(d["app_id"]) if d.get("sale_started") else None)]
            actions += live_actions(live)
            actions += review_actions(revs)
            actions += pick_actions(picks, names)
            actions += chat_actions(chats)
            while True:
                try:
                    ok, errors = helpers.bulk(es, actions, raise_on_error=False)
                    break
                except Exception as e:  # Elasticsearch가 잠깐 안 되면 기다렸다 같은 묶음을 다시
                    log.warning("넣기 실패, 다시: %s", type(e).__name__)
                    time.sleep(10)
            errors = real_errors(errors)
            if errors:
                log.warning("실패 %d건 (첫 오류 종류: %s)", len(errors), next(iter(errors[0].values())).get("error", {}).get("type"))
            consumer.commit()
            log.info("메시지 %d (가격 %d, 방송 %d, 리뷰 %d, 선택 %d, 채팅 %d) → 문서 %d",
                     len(docs) + len(prices) + len(live) + len(revs) + len(picks) + len(chats), len(prices), len(live),
                     len(revs), len(picks), len(chats), ok)
        now = time.time()
        if now - stale_at >= 600:
            try:
                mark_stale(es)
            except Exception as e:
                log.warning("stale 표시 실패: %s", type(e).__name__)
            stale_at = now
        if now - live_at >= 60:
            try:
                n = drop_ended_streams(es)
                if n:
                    log.info("끝난 방송 지움 %d건", n)
            except Exception as e:
                log.warning("끝난 방송 지우기 실패: %s", type(e).__name__)
            live_at = now
        if now - alerts_at >= 3600:
            try:
                drop_old_alerts(es)
            except Exception as e:
                log.warning("옛 알림 지우기 실패: %s", type(e).__name__)
            alerts_at = now
        if now - drop_at >= 86400:
            try:
                drop_old_ts(es)
            except Exception as e:
                log.warning("옛 색인 지우기 실패: %s", type(e).__name__)
            drop_at = now


if __name__ == "__main__":
    sys.exit(main())
