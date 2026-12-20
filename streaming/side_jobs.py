"""Flink 작업 `side`: 가격 비교 (prices_job.py), 지금 방송 목록 (live_streams_job.py), 최근 평판 (reviews_job.py, 12/20),
많이 고르는 게임 (picks_job.py, 12/20),
분당 채팅 수 (chat_job.py, 12/20)를 한 작업으로 돌린다.

작업마다 파이썬 프로세스가 따로 떠서, 둘을 합쳐 메모리를 아낀다 (12/20). game-stats는 상태가 커서 따로 둔다.
체크포인트는 /opt/flink/checkpoints/side 아래.
"""

from pyflink.common import Configuration
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.table import StreamTableEnvironment

import chat_job
import live_streams_job
import picks_job
import prices_job
import reviews_job

CKPT = "file:///opt/flink/checkpoints/side"


def main():
    conf = Configuration()
    conf.set_string("execution.checkpointing.dir", CKPT)
    env = StreamExecutionEnvironment.get_execution_environment(conf)
    env.set_parallelism(1)
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "side")
    t_env.get_config().set("execution.checkpointing.dir", CKPT)
    stmt = t_env.create_statement_set()
    prices_job.add_to(t_env, stmt)
    live_streams_job.add_to(t_env, stmt)
    reviews_job.add_to(t_env, stmt)
    picks_job.add_to(t_env, stmt)
    chat_job.add_to(t_env, stmt)
    stmt.execute()


if __name__ == "__main__":
    main()
