# PyFlink 2.2.1 + Kafka 커넥터. 지난 프로젝트에서 두 사람 컴퓨터에서 돌려 본 조합이다.
FROM flink:2.2.1-java17

USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-venv curl \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/pyflink-venv \
    && /opt/pyflink-venv/bin/pip install --no-cache-dir apache-flink==2.2.1 pandas==2.2.3 kafka-python==2.0.4 \
       psycopg2-binary==2.9.10 python-dotenv==1.0.1 pydantic==2.10.6 elasticsearch==8.17.1
ENV PATH="/opt/pyflink-venv/bin:${PATH}" \
    PYFLINK_CLIENT_EXECUTABLE=/opt/pyflink-venv/bin/python \
    PYFLINK_PYTHON=/opt/pyflink-venv/bin/python \
    PYTHONPATH=/opt/flink/streaming

# JAR를 Git에 올리지 않고 Maven Central에서 받는다. 해시가 다르면 빌드가 멈춘다.
RUN curl -fsSL -o /opt/flink/lib/flink-sql-connector-kafka-5.0.0-2.2.jar \
      https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/5.0.0-2.2/flink-sql-connector-kafka-5.0.0-2.2.jar \
    && echo "7bf2ded1144cb8aece05adcaccbc81b2ac3ef339  /opt/flink/lib/flink-sql-connector-kafka-5.0.0-2.2.jar" | sha1sum -c - \
    && cp /opt/flink/opt/flink-python-*.jar /opt/flink/lib/

RUN mkdir -p /opt/flink/checkpoints && chown flink:flink /opt/flink/checkpoints
USER flink
WORKDIR /opt/flink
