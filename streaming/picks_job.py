"""Flink 흐름 `picks`: Kafka `user-events` → 게임마다 최근 7일 최종 선택 수 → Kafka `game-picks` (홈 "파티픽에서 많이 고르는 게임").

- 최종 선택·취소 (final_pick, final_pick_cancel)만 센다. 셈은 pick_logic.py
- 바뀌면 5초 뒤에 한 번 낸다 (홈은 1분 안에 바뀌면 된다). 한국 자정마다 7일 창을 밀어 다시 낸다 (수가 바뀐 게임만)
- 적재기 (game_stats_loader.py)가 `game-stats`의 `final_picks_7d, picks_updated_at`을 고친다 (방송·동접이 없는 게임도 문서를 만듦)
- side 작업 (streaming/side_jobs.py) 안에서 돈다. 처음 올릴 때는 Kafka에 남은 7일을 처음부터 읽는다

시험: `flink run ... -py picks_job.py --test` 로 따로 올리면 `user-events-test` → `game-picks-test`만 쓴다 (실제 선택 기록과 화면을
건드리지 않음).
"""

import json
import os
import sys

from pyflink.common import Row, Types
from pyflink.datastream import KeyedProcessFunction
from pyflink.datastream.state import ValueStateDescriptor

import pick_logic as L

KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
SETTLE_MS = 5_000


class FinalPicks(KeyedProcessFunction):
    def open(self, ctx):
        self.picks = ctx.get_state(ValueStateDescriptor("picks", Types.PICKLED_BYTE_ARRAY()))
        self.sent = ctx.get_state(ValueStateDescriptor("sent", Types.INT()))        # 마지막으로 낸 수
        self.pending = ctx.get_state(ValueStateDescriptor("pending", Types.LONG()))
        self.midnight = ctx.get_state(ValueStateDescriptor("midnight", Types.LONG()))

    def process_element(self, row, ctx):
        try:
            msg = json.loads(row.line)
        except ValueError:
            return
        now_ms = ctx.timer_service().current_processing_time()
        picks = self.picks.value() or {}
        try:
            changed = L.apply(picks, msg, now_ms)
        except (ValueError, KeyError, TypeError, AttributeError):
            return
        self.picks.update(picks)
        if changed and self.pending.value() is None:
            at = now_ms + SETTLE_MS
            self.pending.update(at)
            ctx.timer_service().register_processing_time_timer(at)
        if self.midnight.value() is None:
            at = L.next_kst_midnight(now_ms)
            self.midnight.update(at)
            ctx.timer_service().register_processing_time_timer(at)

    def on_timer(self, timestamp, ctx):
        picks = L.prune(self.picks.value() or {}, timestamp)
        if self.pending.value() is not None and timestamp >= self.pending.value():
            self.pending.clear()
        midnight = self.midnight.value()
        if midnight is not None and timestamp >= midnight:
            if picks:
                at = L.next_kst_midnight(timestamp)
                self.midnight.update(at)
                ctx.timer_service().register_processing_time_timer(at)
            else:
                self.midnight.clear()
        if picks:
            self.picks.update(picks)
        else:
            self.picks.clear()
        doc = L.make_doc(ctx.get_current_key(), picks, timestamp)
        if doc["final_picks_7d"] != self.sent.value():
            self.sent.update(doc["final_picks_7d"])
            yield Row(k=str(doc["app_id"]), v=L.to_json(doc))


def app_key(row):
    """최종 선택·취소가 아닌 이벤트와 app_id가 없는 이벤트는 0으로 모아 버린다."""
    try:
        msg = json.loads(row.line)
        return int(msg.get("app_id") or 0) if msg.get("type") in L.TYPES else 0
    except (ValueError, TypeError, AttributeError):
        return 0


def add_to(t_env, stmt, src="user-events", sink="game-picks", group="flink-picks"):
    """최종 선택 흐름을 t_env에 만들고 stmt (StatementSet)에 넣는다. streaming/side_jobs.py가 부른다."""
    t_env.execute_sql(f"""
    CREATE TABLE picks_src (line STRING) WITH (
        'connector' = 'kafka', 'topic' = '{src}', 'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = '{group}', 'scan.startup.mode' = 'earliest-offset', 'format' = 'raw')""")
    t_env.execute_sql(f"""
    CREATE TABLE game_picks_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka', 'topic' = '{sink}', 'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw', 'key.fields' = 'k', 'value.format' = 'raw', 'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once')""")
    out = (t_env.to_data_stream(t_env.from_path("picks_src"))
           .filter(lambda row: app_key(row) > 0)
           .key_by(app_key, key_type=Types.INT())
           .process(FinalPicks(), output_type=OUT).uid("final-picks").name("최종 선택 7일"))
    stmt.add_insert("game_picks_sink", t_env.from_data_stream(out))


def main_test():
    """시험용으로 따로 올린다: user-events-test → game-picks-test (체크포인트 없음)."""
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.table import StreamTableEnvironment
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "picks-test")
    stmt = t_env.create_statement_set()
    add_to(t_env, stmt, "user-events-test", "game-picks-test", "flink-picks-test")
    stmt.execute()


if __name__ == "__main__":
    if "--test" in sys.argv:
        main_test()
