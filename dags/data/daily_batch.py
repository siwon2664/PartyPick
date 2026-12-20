"""매일 06:00 KST: 전날 /raw → Spark 정제·일 집계 /clean → Elasticsearch `game-daily` (README 3.7, 4.4). B 담당.

dt = 전날 한국 날짜. 다시 돌리면 같은 날짜 파티션과 같은 문서 ID를 덮어쓴다.
Spark는 이 컨테이너 안에서 local[2]로 돈다 (12/20, 메모리 때문에 클러스터를 뺌).
실패하면 3번 다시 하고, 그래도 안 되면 전날 결과가 그대로 남는다 (트렌드 API는 쌓인 날만 보여 줌).
"""

import sys

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.providers.apache.spark.operators.spark_submit import SparkSubmitOperator

sys.path.insert(0, "/opt/partypick")

DT = "{{ data_interval_start.in_timezone('Asia/Seoul').strftime('%Y-%m-%d') }}"


def upload(dt):
    from batch.kafka_to_hdfs import run as kafka_run
    from batch.raw_to_hdfs import run
    return {"files": run(dt), "kafka": kafka_run()}   # user-events도 (매시 작업이 놓친 시간이 있으면)


def load(dt):
    from batch.load_game_daily import run
    return run(dt)


with DAG(
    dag_id="daily_batch",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 19, 6, tz="Asia/Seoul"),   # 첫 dt = 12/19 (방송 수집 시작일)
    catchup=True,
    max_active_runs=1,
    default_args={"retries": 3, "retry_delay": pendulum.duration(minutes=10)},
    tags=["data", "B"],
) as dag:
    raw = PythonOperator(task_id="upload_raw", python_callable=upload, op_kwargs={"dt": DT},
                         execution_timeout=pendulum.duration(minutes=30))
    clean = SparkSubmitOperator(
        task_id="spark_clean",
        conn_id="spark_default",
        application="/opt/partypick/batch/daily_clean.py",
        application_args=["--dt", DT],
        name="daily-clean",
        driver_memory="1200m",
        conf={"spark.sql.shuffle.partitions": "4", "spark.ui.enabled": "false"},
        execution_timeout=pendulum.duration(hours=1),
    )
    es = PythonOperator(task_id="load_game_daily", python_callable=load, op_kwargs={"dt": DT},
                        execution_timeout=pendulum.duration(minutes=20))
    raw >> clean >> es
