# Spark master·worker 공용. Airflow 이미지와 Python 3.11, pyspark 3.5.4를 맞춘다.
FROM python:3.11-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pyspark==3.5.4
ENV JAVA_HOME=/usr/lib/jvm/default-java \
    SPARK_HOME=/usr/local/lib/python3.11/site-packages/pyspark \
    PYSPARK_PYTHON=python3 \
    SPARK_WORKER_DIR=/tmp/spark-work \
    SPARK_NO_DAEMONIZE=true
ENV PATH="${SPARK_HOME}/bin:${PATH}"
# Airflow 컨테이너의 사용자(uid 50000, gid 0)와 맞춰야 결과 파일을 서로 고칠 수 있다.
RUN useradd --uid 50000 --gid 0 --create-home spark
USER spark
WORKDIR /opt/partypick
