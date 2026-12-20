"""Flink 흐름 `reviews`: Kafka `reviews` → 게임마다 최근 30일 긍정 비율 → Kafka `game-reviews` (README 4.4 최근 평판).

- 같은 리뷰 (recommendation_id)가 다시 와도 한 번만 센다 (수집기 경계·전송 재시도)
- 바뀌면 30초 뒤에 한 번 낸다 (한 바퀴에 리뷰가 몰려도 문서 하나). 새 리뷰가 없어도 하루마다 다시 계산해 낸다 (30일 창이 밀림)
- 적재기 (game_stats_loader.py)가 `game-stats`의 `recent_positive_ratio, recent_reviews_30d, reviews_updated_at`만 고친다
- side 작업 (streaming/side_jobs.py) 안에서 돈다. 30일치 상태는 Flink 체크포인트에 있다 (Kafka는 7일만 보관)
"""

import json
import os
from datetime import datetime, timezone

from pyflink.common import Row, Types
from pyflink.datastream import KeyedProcessFunction
from pyflink.datastream.state import MapStateDescriptor, ValueStateDescriptor

import review_logic as L

KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
SETTLE_MS = 30_000
DAY_MS = 86_400_000


class RecentReviews(KeyedProcessFunction):
    def open(self, ctx):
        self.days = ctx.get_state(ValueStateDescriptor("days", Types.PICKLED_BYTE_ARRAY()))
        self.seen = ctx.get_map_state(MapStateDescriptor("seen", Types.STRING(), Types.INT()))
        self.pending = ctx.get_state(ValueStateDescriptor("pending", Types.LONG()))
        self.daily_at = ctx.get_state(ValueStateDescriptor("daily_at", Types.LONG()))

    def process_element(self, row, ctx):
        try:
            msg = json.loads(row.line)
            rid, app = str(msg["recommendation_id"]), int(msg["app_id"])
        except (ValueError, KeyError, TypeError):
            return
        if self.seen.contains(rid):
            return
        now_ms = ctx.timer_service().current_processing_time()
        now_day = int(now_ms // DAY_MS)
        days = self.days.value() or {}
        try:
            added = L.add(days, msg, now_day)
        except (ValueError, KeyError, TypeError):
            return
        if not added:
            return
        self.seen.put(rid, L.day_of(msg["timestamp_created"]))
        self.days.update(days)
        if self.pending.value() is None:
            at = now_ms + SETTLE_MS
            self.pending.update(at)
            ctx.timer_service().register_processing_time_timer(at)
        if self.daily_at.value() is None:
            self.daily_at.update(now_ms + DAY_MS)
            ctx.timer_service().register_processing_time_timer(now_ms + DAY_MS)

    def on_timer(self, timestamp, ctx):
        now_day = int(timestamp // DAY_MS)
        days = L.prune(self.days.value() or {}, now_day)
        self.days.update(days)
        if self.pending.value() is not None and timestamp >= self.pending.value():
            self.pending.clear()
        daily = self.daily_at.value()
        if daily is not None and timestamp >= daily:  # 하루 한 번: 오래된 리뷰 번호를 지우고 다음 날을 건다
            old = [k for k, d in self.seen.items() if d <= now_day - L.WINDOW_DAYS]
            for k in old:
                self.seen.remove(k)
            self.daily_at.update(timestamp + DAY_MS)
            ctx.timer_service().register_processing_time_timer(timestamp + DAY_MS)
        now = datetime.fromtimestamp(timestamp / 1000, timezone.utc)
        doc = L.make_doc(ctx.get_current_key(), days, now)
        yield Row(k=str(doc["app_id"]), v=L.to_json(doc))


def app_key(row):
    try:
        return int(json.loads(row.line).get("app_id") or 0)
    except ValueError:
        return 0


def add_to(t_env, stmt):
    """최근 평판 흐름을 t_env에 만들고 stmt (StatementSet)에 넣는다. streaming/side_jobs.py가 부른다.
    처음 올릴 때는 Kafka에 남은 처음부터 읽는다 (수집기가 지난 30일을 채워 보냄)."""
    t_env.execute_sql(f"""
    CREATE TABLE reviews_src (line STRING) WITH (
        'connector' = 'kafka', 'topic' = 'reviews', 'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = 'flink-reviews', 'scan.startup.mode' = 'earliest-offset', 'format' = 'raw')""")
    t_env.execute_sql(f"""
    CREATE TABLE game_reviews_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka', 'topic' = 'game-reviews', 'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw', 'key.fields' = 'k', 'value.format' = 'raw', 'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once')""")
    out = (t_env.to_data_stream(t_env.from_path("reviews_src"))
           .key_by(app_key, key_type=Types.INT())
           .process(RecentReviews(), output_type=OUT).uid("recent-reviews").name("최근 평판"))
    stmt.add_insert("game_reviews_sink", t_env.from_data_stream(out))
