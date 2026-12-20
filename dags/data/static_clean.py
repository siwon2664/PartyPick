"""손으로 켬: 팀 공유 데이터 → /raw/static → Spark → /clean의 games_dim, owned_games, coplay → coplay 색인 (README 3.7). B 담당.

보유 게임은 다시 모으지 않으므로 (CLAUDE.md) 정해진 때 없이 필요할 때 한 번 돌린다 (Airflow 화면의 ▶ 또는
`airflow dags trigger static_clean`). dt = 돌린 날 (한국 날짜). 같은 날 다시 돌리면 그 파티션과 그날 색인을 덮어쓴다.
"""

import sys

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.providers.apache.spark.operators.spark_submit import SparkSubmitOperator

sys.path.insert(0, "/opt/partypick")

DT = "{{ logical_date.in_timezone('Asia/Seoul').strftime('%Y-%m-%d') }}"


def upload():
    from batch.static_clean import upload as run
    return run()


def index(dt):
    from batch.static_clean import index as run
    return run(dt)


with DAG(
    dag_id="static_clean",
    schedule=None,
    start_date=pendulum.datetime(2026, 12, 20, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": pendulum.duration(minutes=5)},
    tags=["data", "B"],
) as dag:
    raw = PythonOperator(task_id="upload_static", python_callable=upload,
                         execution_timeout=pendulum.duration(minutes=30))
    clean = SparkSubmitOperator(
        task_id="spark_static_clean",
        conn_id="spark_default",
        application="/opt/partypick/batch/static_clean.py",
        application_args=["--dt", DT],
        name="static-clean",
        driver_memory="1200m",
        conf={"spark.sql.shuffle.partitions": "4", "spark.ui.enabled": "false"},
        execution_timeout=pendulum.duration(hours=1),
    )
    es = PythonOperator(task_id="index_coplay", python_callable=index, op_kwargs={"dt": DT},
                        execution_timeout=pendulum.duration(minutes=30))
    raw >> clean >> es
