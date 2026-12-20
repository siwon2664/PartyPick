# Airflow 2.10.5. spark-submit 드라이버와 GMS 임베딩 작업이 이 안에서 돈다.
FROM apache/airflow:2.10.5-python3.11
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*
ENV JAVA_HOME=/usr/lib/jvm/default-java
USER airflow
# scipy는 coplay 행렬 곱셈 (batch/static_clean.py, 12/20).
# elasticsearch 8.17.1, hdfs 2.7.3, requests, pandas, pyarrow는 제약 파일이 정한 버전으로 들어간다.
RUN pip install --no-cache-dir "apache-airflow==2.10.5" apache-airflow-providers-apache-spark \
        elasticsearch hdfs requests pandas pyarrow kafka-python scipy \
        --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt" \
    && pip install --no-cache-dir pyspark==3.5.4
ENV PYSPARK_PYTHON=python3 \
    PYSPARK_DRIVER_PYTHON=python3
