"""매시 20분: 수집기 파일과 Kafka에만 있는 user-events를 HDFS /raw로 올리고 (batch/raw_to_hdfs.py,
batch/kafka_to_hdfs.py, README 3.7), 단계별 건수를 맞춰 본다
(batch/pipeline_check.py, README 4.6 → Elasticsearch pipeline-checks). B 담당."""

import sys

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator

sys.path.insert(0, "/opt/partypick")


def upload():
    from batch.raw_to_hdfs import run
    return run()


def upload_kafka():
    from batch.kafka_to_hdfs import run
    return run()


def check():
    from batch.pipeline_check import run
    return run()


with DAG(
    dag_id="raw_to_hdfs",
    schedule="20 * * * *",
    start_date=pendulum.datetime(2026, 12, 20, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": pendulum.duration(minutes=5)},
    tags=["data", "B"],
) as dag:
    up = PythonOperator(task_id="upload_raw", python_callable=upload,
                        execution_timeout=pendulum.duration(minutes=30))
    # 차이가 있어도 실패로 두지 않는다 (Kibana에서 본다). 세는 일 자체가 실패하면 다시 한다
    cnt = PythonOperator(task_id="check_counts", python_callable=check,
                         execution_timeout=pendulum.duration(minutes=20))
    kafka = PythonOperator(task_id="upload_kafka", python_callable=upload_kafka,
                           execution_timeout=pendulum.duration(minutes=20))
    [up, kafka] >> cnt
