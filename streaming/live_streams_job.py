"""Flink 작업 `live-streams`: Kafka `stream-viewers` → 매핑 표로 `app_id`를 붙임 → Kafka `live-streams` (README 3.6, 4.9).

- 스팀 게임에 이어진 방송만 낸다 (매핑 표 계약 ⑥: 스팀 게임만 트렌드·추천에 씀. Elasticsearch 메모리도 아낌)
- 매핑 표 (PostgreSQL `category_map`)는 10분마다 다시 읽는다
- Elasticsearch에는 streaming/game_stats_loader.py가 넣고, `polled_at`이 10분 넘은 방송 (끝난 방송)을 지운다
- 상태가 없는 작업이라 다시 올릴 때 10분 전부터 읽는다. 체크포인트는 /opt/flink/checkpoints/live-streams 아래
"""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from pyflink.common import Configuration, Row, Types
from pyflink.datastream import FlatMapFunction, StreamExecutionEnvironment
from pyflink.table import StreamTableEnvironment

from game_stats import KAFKA, MAP_EVERY, load_category_map
from stats_logic import live_doc

CKPT = "file:///opt/flink/checkpoints/live-streams"
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
log = logging.getLogger("live_streams")


class Attach(FlatMapFunction):
    def open(self, ctx):
        self.cmap, self.map_at = {}, 0

    def mapping(self):
        if time.time() - self.map_at >= MAP_EVERY or not self.cmap:
            try:
                self.cmap = load_category_map()
            except Exception as e:
                log.warning("매핑 표 읽기 실패: %s", type(e).__name__)
            self.map_at = time.time()
        return self.cmap

    def flat_map(self, row):
        try:
            msg = json.loads(row.line)
        except ValueError:
            return
        doc = live_doc(msg, self.mapping())
        if doc:
            yield Row(k=f"{doc['platform']}:{doc['stream_id']}", v=json.dumps(doc, ensure_ascii=False))


def main():
    conf = Configuration()
    conf.set_string("execution.checkpointing.dir", CKPT)
    env = StreamExecutionEnvironment.get_execution_environment(conf)
    env.set_parallelism(1)
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "live-streams")
    t_env.get_config().set("execution.checkpointing.dir", CKPT)
    start_ms = int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp() * 1000)
    t_env.execute_sql(f"""
    CREATE TABLE live_src (line STRING) WITH (
        'connector' = 'kafka', 'topic' = 'stream-viewers', 'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = 'flink-live-streams', 'scan.startup.mode' = 'timestamp',
        'scan.startup.timestamp-millis' = '{start_ms}', 'format' = 'raw')""")
    t_env.execute_sql(f"""
    CREATE TABLE live_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka', 'topic' = 'live-streams', 'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw', 'key.fields' = 'k', 'value.format' = 'raw', 'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once')""")
    out = (t_env.to_data_stream(t_env.from_path("live_src"))
           .flat_map(Attach(), output_type=OUT).uid("attach").name("매핑 붙이기"))
    t_env.from_data_stream(out).execute_insert("live_sink")


if __name__ == "__main__":
    main()
