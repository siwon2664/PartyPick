"""매시 20분: 수집기 파일을 HDFS /raw로 올린다 (batch/raw_to_hdfs.py, README 3.7). B 담당."""

import sys

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator

sys.path.insert(0, "/opt/partypick")


def upload():
    from batch.raw_to_hdfs import run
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
    PythonOperator(task_id="upload_raw", python_callable=upload,
                   execution_timeout=pendulum.duration(minutes=30))
