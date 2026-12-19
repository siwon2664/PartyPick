"""Flink 작업 `game-stats`: 방송·동접 → 매핑 → 게임마다 1분 집계 → Kafka `game-stats` 토픽 (README 3.4, 4.9).

    docker compose up -d flink-submit        # 보통은 이것이 알아서 올린다 (streaming/submit.sh)

흐름
- `stream-viewers` → 플랫폼마다 한 바퀴 (같은 polled_at)를 모은다. 같은 방송은 한 번만 센다 (Kafka 중복).
  다 모였다는 신호는 둘이다. 새 줄이 20초 동안 안 오면 (보통 때), 또는 워터마크가 그 시각을 지나면
  (밀린 것을 따라잡을 때. 파티션마다 읽는 속도가 달라도 순서가 맞는다)
- 매핑 표 (PostgreSQL `category_map`)를 10분마다 다시 읽어 `app_id`를 붙인다. 스팀 게임만 남는다
- `player-counts` → 동접 (null은 모르는 값이라 넣지 않는다)
- 게임마다 최신 값과 평소 값을 들고 있다가, 값이 바뀌면 5초 모아서 한 번 보낸다 (key = app_id)
- Elasticsearch에는 streaming/game_stats_loader.py가 넣는다
"""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from pyflink.common import Row, Types
from pyflink.datastream import KeyedProcessFunction, StreamExecutionEnvironment, TimeDomain
from pyflink.datastream.state import ValueStateDescriptor
from pyflink.table import StreamTableEnvironment

import stats_logic as L

KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
STARTED_AT = L.parse_ts(os.environ.get("TREND_STARTED_AT", "2026-12-19T08:37:00Z"))  # 방송 수집 시작 (17:37 KST)
QUIET_MS = 20_000          # 이만큼 새 줄이 없으면 한 바퀴가 다 왔다고 본다
LIVE_WITHIN = 600          # 이보다 오래된 바퀴는 워터마크로만 닫는다 (따라잡는 중에 반쪽으로 닫지 않게)
EMIT_DELAY_MS = 5_000
MAP_EVERY = 600
EVENT = Types.ROW_NAMED(["app_id", "metric", "polled_at", "value"],
                        [Types.INT(), Types.STRING(), Types.LONG(), Types.LONG()])
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
log = logging.getLogger("game_stats")


def source_sql(name, topic, start_ms):
    """Kafka 메시지 시각 (= polled_at, 보내기에서 넣음)을 이벤트 시각으로 쓴다."""
    return f"""
    CREATE TABLE {name} (
        line STRING,
        ts TIMESTAMP_LTZ(3) METADATA FROM 'timestamp' VIRTUAL,
        WATERMARK FOR ts AS ts - INTERVAL '1' SECOND
    ) WITH (
        'connector' = 'kafka',
        'topic' = '{topic}',
        'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = 'flink-game-stats',
        'scan.startup.mode' = 'timestamp',
        'scan.startup.timestamp-millis' = '{start_ms}',
        'format' = 'raw'
    )"""


SINK_SQL = f"""
    CREATE TABLE game_stats_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka',
        'topic' = 'game-stats',
        'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw',
        'key.fields' = 'k',
        'value.format' = 'raw',
        'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once'
    )"""


def load_category_map():
    """(platform, category_id) → app_id. 스팀 게임만 (계약 ⑥)."""
    import psycopg2
    conn = psycopg2.connect(host=os.environ["POSTGRES_HOST"], port=os.environ.get("POSTGRES_PORT", "5432"),
                            dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
                            password=os.environ["POSTGRES_PASSWORD"], connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT platform, category_id, app_id FROM category_map WHERE is_game AND app_id IS NOT NULL")
            return {(p, c): int(a) for p, c, a in cur.fetchall()}
    finally:
        conn.close()


class Assemble(KeyedProcessFunction):
    """플랫폼마다 한 바퀴를 모아 게임마다 시청자 합을 낸다 (key = platform)."""

    def open(self, ctx):
        self.state = ctx.get_state(ValueStateDescriptor("assemble", Types.PICKLED_BYTE_ARRAY()))
        self.cmap, self.map_at = {}, 0

    def mapping(self):
        if time.time() - self.map_at >= MAP_EVERY or not self.cmap:
            try:
                self.cmap = load_category_map()
                log.info("매핑 표 %d개", len(self.cmap))
            except Exception as e:  # DB가 잠깐 안 되면 이전 표를 쓴다
                log.warning("매핑 표 읽기 실패: %s", type(e).__name__)
            self.map_at = time.time()
        return self.cmap

    def get(self):
        return self.state.value() or {"snaps": {}, "known": {}, "closed_upto": 0}

    def process_element(self, row, ctx):
        msg = json.loads(row.line)
        if not msg.get("polled_at"):
            return
        polled = L.parse_ts(msg["polled_at"])
        st = self.get()
        if polled <= st["closed_upto"]:
            return  # 이미 닫은 바퀴의 늦은 중복
        snap = st["snaps"].get(polled)
        if snap is None:
            snap = st["snaps"][polled] = {"snap": L.Snapshot(polled), "last": 0, "sent": -1}
            ctx.timer_service().register_event_time_timer(polled * 1000)
        if snap["snap"].add(msg):
            now_ms = ctx.timer_service().current_processing_time()
            snap["last"] = now_ms
            if polled >= time.time() - LIVE_WITHIN:
                ctx.timer_service().register_processing_time_timer(now_ms + QUIET_MS)
        self.state.update(st)

    def close_snap(self, platform, st, polled):
        snap = st["snaps"][polled]
        if snap["sent"] == len(snap["snap"].streams):
            return []  # 이미 보낸 그대로
        snap["sent"] = len(snap["snap"].streams)
        per_app = snap["snap"].per_app(platform, self.mapping())
        return L.snapshot_events(platform, polled, per_app, st["known"])

    def on_timer(self, timestamp, ctx):
        platform = ctx.get_current_key()
        st = self.get()
        out = []
        if ctx.time_domain() == TimeDomain.EVENT_TIME:
            for polled in sorted(p for p in st["snaps"] if p * 1000 <= timestamp):
                out += self.close_snap(platform, st, polled)
                del st["snaps"][polled]
                st["closed_upto"] = max(st["closed_upto"], polled)
        else:
            for polled in sorted(st["snaps"]):
                if timestamp - st["snaps"][polled]["last"] >= QUIET_MS - 50:
                    out += self.close_snap(platform, st, polled)
        self.state.update(st)
        for app, metric, polled, value in out:
            yield Row(app_id=app, metric=metric, polled_at=polled, value=value)


class GameStats(KeyedProcessFunction):
    """게임마다 값을 들고 있다가 문서를 낸다 (key = app_id)."""

    def open(self, ctx):
        self.state = ctx.get_state(ValueStateDescriptor("game", Types.PICKLED_BYTE_ARRAY()))
        self.pending = ctx.get_state(ValueStateDescriptor("pending", Types.BOOLEAN()))

    def process_element(self, ev, ctx):
        st = self.state.value() or L.new_state()
        if L.add_sample(st, ev.metric, ev.polled_at, ev.value):
            self.state.update(st)
            if not self.pending.value():
                ctx.timer_service().register_processing_time_timer(
                    ctx.timer_service().current_processing_time() + EMIT_DELAY_MS)
                self.pending.update(True)

    def on_timer(self, timestamp, ctx):
        self.pending.clear()
        st = self.state.value()
        if st and st["now"]:
            app = ctx.get_current_key()
            doc = L.mark_surge(st, L.make_doc(app, st, STARTED_AT))
            self.state.update(st)
            yield Row(k=str(app), v=L.to_json(doc))


def players_event(row):
    msg = json.loads(row.line)
    if msg.get("player_count") is None or msg.get("app_id") is None or not msg.get("polled_at"):
        return []
    return [Row(app_id=int(msg["app_id"]), metric="players", polled_at=L.parse_ts(msg["polled_at"]),
                value=int(msg["player_count"]))]


def main():
    logging.basicConfig(level=logging.INFO)
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "game-stats")
    # 처음 올릴 때 (체크포인트 없이)는 평소 값을 다시 채우려고 3일 1시간 전부터 읽는다. Kafka는 7일 보관
    start_ms = int((datetime.now(timezone.utc) - timedelta(days=3, hours=1)).timestamp() * 1000)
    t_env.execute_sql(source_sql("stream_viewers_src", "stream-viewers", start_ms))
    t_env.execute_sql(source_sql("player_counts_src", "player-counts", start_ms))
    t_env.execute_sql(SINK_SQL)

    viewers = (t_env.to_data_stream(t_env.from_path("stream_viewers_src"))
               .key_by(lambda r: json.loads(r.line).get("platform") or "", key_type=Types.STRING())
               .process(Assemble(), output_type=EVENT).uid("assemble").name("방송 한 바퀴 모으기"))
    players = (t_env.to_data_stream(t_env.from_path("player_counts_src"))
               .flat_map(players_event, output_type=EVENT).uid("players").name("동접"))
    stats = (viewers.union(players)
             .key_by(lambda e: e.app_id, key_type=Types.INT())
             .process(GameStats(), output_type=OUT).uid("game-stats").name("게임마다 집계"))
    t_env.from_data_stream(stats).execute_insert("game_stats_sink")


if __name__ == "__main__":
    main()
