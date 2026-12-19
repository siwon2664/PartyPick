"""Flink 작업 `prices`: Kafka `prices` → 게임마다 지난 가격과 비교 → Kafka `game-prices` (README 3.4 알림, 3.6).

- 매시 가격 한 줄마다 games 색인에 넣을 가격 문서를 낸다 (`price_krw, discount_pct, price_updated_at`)
- 지난번 할인 0 → 이번 할인 > 0이면 `sale_started: true` → 적재기가 `alerts`에 `sale_start`를 남긴다
- Elasticsearch에는 streaming/game_stats_loader.py가 넣는다 (game-stats와 같은 적재기)
- 체크포인트는 /opt/flink/checkpoints/prices 아래 (game-stats와 섞이지 않게)
"""

import json
import os
from datetime import datetime, timedelta, timezone

from pyflink.common import Configuration, Row, Types
from pyflink.datastream import KeyedProcessFunction, StreamExecutionEnvironment
from pyflink.datastream.state import ValueStateDescriptor
from pyflink.table import StreamTableEnvironment

import price_logic as P

KAFKA = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
OUT = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])


class Prices(KeyedProcessFunction):
    def open(self, ctx):
        self.last = ctx.get_state(ValueStateDescriptor("last", Types.PICKLED_BYTE_ARRAY()))

    def process_element(self, row, ctx):
        try:
            msg = json.loads(row.line)
        except ValueError:
            return
        last, doc = P.step(self.last.value(), msg)
        if doc is not None:
            self.last.update(last)
            yield Row(k=str(doc["app_id"]), v=P.to_json(doc))


def app_key(row):
    try:
        return int(json.loads(row.line).get("app_id") or 0)
    except ValueError:
        return 0


def main():
    conf = Configuration()
    conf.set_string("execution.checkpointing.dir", "file:///opt/flink/checkpoints/prices")
    env = StreamExecutionEnvironment.get_execution_environment(conf)
    env.set_parallelism(1)
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "prices")
    t_env.get_config().set("execution.checkpointing.dir", "file:///opt/flink/checkpoints/prices")
    # 처음 올릴 때는 지난 바퀴와 비교하려고 2시간 전부터 읽는다 (가격은 1시간마다)
    start_ms = int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp() * 1000)
    t_env.execute_sql(f"""
    CREATE TABLE prices_src (line STRING) WITH (
        'connector' = 'kafka', 'topic' = 'prices', 'properties.bootstrap.servers' = '{KAFKA}',
        'properties.group.id' = 'flink-prices', 'scan.startup.mode' = 'timestamp',
        'scan.startup.timestamp-millis' = '{start_ms}', 'format' = 'raw')""")
    t_env.execute_sql(f"""
    CREATE TABLE game_prices_sink (k STRING, v STRING) WITH (
        'connector' = 'kafka', 'topic' = 'game-prices', 'properties.bootstrap.servers' = '{KAFKA}',
        'key.format' = 'raw', 'key.fields' = 'k', 'value.format' = 'raw', 'value.fields-include' = 'EXCEPT_KEY',
        'sink.delivery-guarantee' = 'at-least-once')""")
    out = (t_env.to_data_stream(t_env.from_path("prices_src"))
           .key_by(app_key, key_type=Types.INT())
           .process(Prices(), output_type=OUT).uid("prices").name("가격 비교"))
    t_env.from_data_stream(out).execute_insert("game_prices_sink")


if __name__ == "__main__":
    main()
