"""Flink 흐름 `chat`: Kafka `chat-counts` → 매핑 표로 app_id → 게임마다 1분 채팅 수 → Kafka `game-chat` (README 3.4 chat_per_min).

- 수집기 (collectors/twitch_chat.py)는 Twitch 채널마다 1분에 한 줄을 낸다. `game_id`는 Twitch 카테고리 번호
- 매핑 표 (PostgreSQL `category_map`)를 10분마다 다시 읽는다. 스팀 게임만 남는다
- 1분의 첫 줄이 오고 15초 뒤에 그 1분을 닫아 한 번 낸다. 3분 동안 새 1분이 없으면 (지켜보는 채널이 없어짐) null을 낸다
- 적재기 (game_stats_loader.py)가 `game-stats`의 `chat_per_min, chat_channels, chat_minute`만 고친다 (문서가 없으면 건너뜀)
- side 작업 (streaming/side_jobs.py) 안에서 돈다. 처음 올릴 때는 지금부터 읽는다 (지난 채팅 수는 화면에 쓰지 않음)
"""

import json
import logging
import os
import time

from pyflink.common import Row, Types
from pyflink.datastream import FlatMapFunction, KeyedProcessFunction
from pyflink.datastream.state import ValueStateDescriptor

import chat_logic as L
from game_stats import KAFKA, MAP_EVERY, load_category_map

EVENT = Types.ROW_NAMED(["app_id", "minute", "channel", "count"],
                        [Types.INT(), Types.LONG(), Types.STRING(), Types.LONG()])
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
SETTLE_MS = 15_000
GONE_MS = 180_000
log = logging.getLogger("chat_job")


class ToApp(FlatMapFunction):
    """chat-counts 한 줄 → (app_id, 1분, 채널, 수). 스팀 게임에 이어지지 않은 카테고리는 버린다."""

    def open(self, ctx):
        self.cmap, self.map_at = {}, 0

    def flat_map(self, row):
        if time.time() - self.map_at >= MAP_EVERY or not self.cmap:
            try:
                self.cmap = load_category_map()
            except Exception as e:  # DB가 잠깐 안 되면 이전 표를 쓴다
                log.warning("매핑 표 읽기 실패: %s", type(e).__name__)
            self.map_at = time.time()
        try:
            msg = json.loads(row.line)
            app = self.cmap.get(("twitch", str(msg["game_id"])))
            if app is None or msg.get("message_count") is None:
                return
            yield Row(app_id=app, minute=L.parse_ts(msg["minute"]), channel=str(msg["channel"]),
                      count=int(msg["message_count"]))
        except (ValueError, KeyError, TypeError):
            return


class ChatPerGame(KeyedProcessFunction):
    def open(self, ctx):
        self.minutes = ctx.get_state(ValueStateDescriptor("minutes", Types.PICKLED_BYTE_ARRAY()))
        self.closed = ctx.get_state(ValueStateDescriptor("closed", Types.LONG()))     # 마지막으로 낸 1분
        self.pending = ctx.get_state(ValueStateDescriptor("pending", Types.LONG()))
        self.gone_at = ctx.get_state(ValueStateDescriptor("gone_at", Types.LONG()))

    def process_element(self, ev, ctx):
        minutes = self.minutes.value() or {}
        if not L.add(minutes, ev.minute, ev.channel, ev.count, self.closed.value() or 0):
            return
        self.minutes.update(minutes)
        if self.pending.value() is None:
            at = ctx.timer_service().current_processing_time() + SETTLE_MS
            self.pending.update(at)
            ctx.timer_service().register_processing_time_timer(at)

    def on_timer(self, timestamp, ctx):
        app = ctx.get_current_key()
        pending, gone = self.pending.value(), self.gone_at.value()
        if pending is not None and timestamp >= pending:
            self.pending.clear()
            minutes = self.minutes.value() or {}
            if minutes:
                last = max(minutes)
                doc = L.make_doc(app, last, minutes[last])
                self.closed.update(last)
                self.minutes.clear()
                at = timestamp + GONE_MS
                self.gone_at.update(at)
                ctx.timer_service().register_processing_time_timer(at)
                yield Row(k=str(app), v=L.to_json(doc))
        if gone is not None and timestamp >= gone and self.pending.value() is None:
            self.gone_at.clear()
            yield Row(k=str(app), v=L.to_json(L.gone_doc(app, self.closed.value() or 0)))


def add_to(t_env, stmt):
    """채팅 흐름을 t_env에 만들고 stmt (StatementSet)에 넣는다. streaming/side_jobs.py가 부른다."""
    t_env.execute_sql(f"""
    CREATE TABLE chat_src (line STRING) WITH (
        'connector' = 'kafka', 'topic' = 'chat-counts', 'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = 'flink-chat', 'scan.startup.mode' = 'latest-offset', 'format' = 'raw')""")
    t_env.execute_sql(f"""
    CREATE TABLE game_chat_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka', 'topic' = 'game-chat', 'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw', 'key.fields' = 'k', 'value.format' = 'raw', 'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once')""")
    out = (t_env.to_data_stream(t_env.from_path("chat_src"))
           .flat_map(ToApp(), output_type=EVENT).uid("chat-to-app").name("채팅 매핑")
           .key_by(lambda e: e.app_id, key_type=Types.INT())
           .process(ChatPerGame(), output_type=OUT).uid("chat-per-game").name("게임마다 분당 채팅"))
    stmt.add_insert("game_chat_sink", t_env.from_data_stream(out))
