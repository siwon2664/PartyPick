"""Spark 일 배치: 하루치 /raw를 정제해 /clean에 쓰고 게임별 일 집계 game_daily를 만든다 (README 3.7, 계약 ③).

    spark-submit --master local[2] batch/daily_clean.py --dt 2026-12-19

읽는 것  /raw/{stream_viewers/*, player_counts, prices, collection_log}/dt={dt}/  + PostgreSQL category_map
         /raw/reviews/ 전부 (리뷰는 쓴 날과 받은 날이 달라서. 지난 30일을 나중에 채워 받음)
         /raw/user_events/dt={dt-1, dt, dt+1}/ (Kafka 시각으로 나뉘어 있어 경계의 이벤트를 놓치지 않게, 12/20)
쓰는 것  /clean/stream_viewers, /clean/player_counts, /clean/prices, /clean/game_daily  (dt 파티션, 그날만 덮어씀)
         /clean/reviews (리뷰를 쓴 한국 날짜 파티션. 모든 /raw를 다시 읽어 만들므로 있는 날짜를 모두 덮어씀)
         /clean/user_events (created_at의 한국 날짜 = dt인 이벤트, event_id로 중복을 뺌. 12/20)
         /checks/daily_clean/dt={dt}/  (단계별 건수와 가공이 빈 건수 quality, README 4.6. batch/quality.py)

game_daily 규칙
- 방송 시청자: 스팀 게임으로 이어진 방송 (매핑 표, Flink와 같은 기준)만. 바퀴 (polled_at)마다 게임별로 더한 뒤,
  그 플랫폼 수집기가 ok로 돈 바퀴 수로 나눈 평균과 바퀴 중 최고. 방송이 없던 바퀴는 0으로 센다
- 수집기가 하루 내내 안 돈 플랫폼은 null (0과 구분, README 4.4). 돈 바퀴만 센다
- 동접: 그날 잰 값의 평균·최고 (게임마다 재는 간격이 다름: 상위 50개 5분, 다음 500개 1시간, 나머지 하루 1번)
- 가격: 그날 가장 낮은 판매가, 가장 큰 할인율 (0~1)
- 새 리뷰·긍정 비율: 그날 (한국 날짜) 쓴 리뷰 수와 그중 추천 비율. 리뷰 수집기는 동접 상위 550개만 받으므로
  리뷰가 없는 게임은 null (0과 구분할 수 없어서. 12/20)
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from pyspark.sql import SparkSession, functions as F, types as T

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # spark-submit에서 batch.quality를 찾게
from batch import quality as Q  # noqa: E402

HDFS = os.environ.get("HDFS_URL", "hdfs://namenode:8020")
PLATFORMS = ["twitch", "chzzk", "soop"]

SV = T.StructType([T.StructField(n, t) for n, t in [
    ("platform", T.StringType()), ("stream_id", T.StringType()), ("category_id", T.StringType()),
    ("category_name", T.StringType()), ("title", T.StringType()), ("viewer_count", T.LongType()),
    ("language", T.StringType()), ("started_at", T.StringType()), ("polled_at", T.StringType())]])
PC = T.StructType([T.StructField("app_id", T.LongType()), T.StructField("player_count", T.LongType()),
                   T.StructField("polled_at", T.StringType())])
PR = T.StructType([T.StructField(n, t) for n, t in [
    ("app_id", T.LongType()), ("currency", T.StringType()), ("initial", T.LongType()), ("final", T.LongType()),
    ("discount_pct", T.DoubleType()), ("polled_at", T.StringType()), ("discount_end_at", T.StringType())]])
RV = T.StructType([T.StructField(n, t) for n, t in [
    ("app_id", T.LongType()), ("recommendation_id", T.StringType()), ("voted_up", T.BooleanType()),
    ("playtime_at_review", T.LongType()), ("timestamp_created", T.StringType()), ("language", T.StringType()),
    ("polled_at", T.StringType())]])
UE = T.StructType([T.StructField(n, t) for n, t in [
    ("event_id", T.StringType()), ("session_id", T.StringType()), ("type", T.StringType()), ("run_id", T.StringType()),
    ("app_id", T.LongType()), ("created_at", T.StringType())]])
LG = T.StructType([T.StructField(n, T.StringType()) for n in ["source", "polled_at", "status"]]
                  + [T.StructField("row_count", T.LongType())])


def ts(col):
    return F.to_timestamp(F.col(col), "yyyy-MM-dd'T'HH:mm:ss'Z'")


def raw_paths(spark, sources, dt):
    """있는 /raw 경로만 (없는 경로를 주면 Spark가 멈춘다)."""
    jvm = spark._jvm
    fs = jvm.org.apache.hadoop.fs.FileSystem.get(jvm.java.net.URI(HDFS), spark._jsc.hadoopConfiguration())
    out = []
    for s in sources:
        p = f"{HDFS}/raw/{s}/dt={dt}"
        if fs.exists(jvm.org.apache.hadoop.fs.Path(p)):
            out.append(f"{p}/hour=*/*.jsonl.gz")
    return out


def read(spark, schema, sources, dt):
    paths = raw_paths(spark, sources, dt)
    if not paths:
        return spark.createDataFrame([], schema)
    return spark.read.schema(schema).json(paths)


def read_all(spark, schema, source):
    """/raw/{source}의 모든 날짜."""
    jvm = spark._jvm
    fs = jvm.org.apache.hadoop.fs.FileSystem.get(jvm.java.net.URI(HDFS), spark._jsc.hadoopConfiguration())
    if not fs.exists(jvm.org.apache.hadoop.fs.Path(f"{HDFS}/raw/{source}")):
        return spark.createDataFrame([], schema)
    return spark.read.schema(schema).json(f"{HDFS}/raw/{source}/dt=*/hour=*/*.jsonl.gz")


def category_map(spark):
    """매핑 표 전부 (is_game이 null인 확인 전 줄까지). 집계에는 is_game이고 app_id가 있는 줄만 쓴다."""
    import psycopg2
    conn = psycopg2.connect(host=os.environ["POSTGRES_HOST"], port=os.environ.get("POSTGRES_PORT", "5432"),
                            dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
                            password=os.environ["POSTGRES_PASSWORD"], connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT platform, category_id, is_game, app_id FROM category_map")
            rows = [(p, c, g, None if a is None else int(a)) for p, c, g, a in cur.fetchall()]
    finally:
        conn.close()
    schema = T.StructType([T.StructField("platform", T.StringType()), T.StructField("category_id", T.StringType()),
                           T.StructField("is_game", T.BooleanType()), T.StructField("app_id", T.LongType())])
    return spark.createDataFrame(rows, schema)


def write(df, table):
    (df.write.mode("overwrite").partitionBy("dt").parquet(f"{HDFS}/clean/{table}"))


def bad_rows(df, keys=(), times=(), optional_times=(), cast_times=(), nullable=()):
    """(전체 줄, 변환 실패 줄, {항목: 값 없는 줄}). README 4.6 가공이 빈 건수, batch/quality.py.

    변환 실패: 깨진 줄·자료형이 틀린 줄 (_corrupt_record), 시각 형식이 틀림, 줄을 가리키는 번호 (keys)가 없음.
    값 없음: nullable 항목이 원래 null인 줄 (모름. 0으로 바꾸지 않음)."""
    cond = F.col("_corrupt_record").isNotNull()
    for c in keys:
        cond = cond | F.col(c).isNull()
    for c in times:
        cond = cond | ts(c).isNull()
    for c in optional_times:
        cond = cond | (F.col(c).isNotNull() & ts(c).isNull())
    for c in cast_times:
        cond = cond | F.col(c).cast("timestamp").isNull()
    ok = F.col("_corrupt_record").isNull()
    r = df.agg(F.count(F.lit(1)).alias("n"), F.sum(cond.cast("int")).alias("bad"),
               *[F.sum((ok & F.col(c).isNull()).cast("int")).alias(f"e_{c}") for c in nullable]).collect()[0]
    return r["n"], r["bad"] or 0, {c: r[f"e_{c}"] or 0 for c in nullable}


def read_checked(spark, schema, sources, dt):
    """깨진 줄을 _corrupt_record로 남겨 읽는다 (가공이 빈 건수용. 정제는 read로 따로 읽음)."""
    schema = T.StructType(schema.fields + [T.StructField("_corrupt_record", T.StringType())])
    paths = raw_paths(spark, sources, dt)
    if not paths:
        return spark.createDataFrame([], schema)
    return spark.read.schema(schema).option("columnNameOfCorruptRecord", "_corrupt_record").json(paths).cache()


def mapping_state(sv, cmap_all):
    """방송 줄마다 매핑 상태 (batch/quality.py의 CLASSES)."""
    m = cmap_all.select("platform", "category_id", "is_game", F.col("app_id").alias("m_app"), F.lit(True).alias("in_map"))
    return (sv.select("platform", "category_id", "category_name", "viewer_count")
            .join(F.broadcast(m), ["platform", "category_id"], "left")
            .withColumn("cls", F.when(F.col("category_id").isNull(), "no_category")
                        .when(F.col("in_map").isNull(), "unknown")
                        .when(F.col("is_game").isNull(), "unconfirmed")
                        .when(~F.col("is_game"), "not_game")
                        .when(F.col("m_app").isNull(), "not_steam")
                        .otherwise("steam")))


def quality(spark, sv_raw, cmap_all, dt):
    sv = sv_raw.dropDuplicates(["platform", "stream_id", "polled_at"])
    st = mapping_state(sv, cmap_all).cache()
    groups = [(r["platform"], r["cls"], r["rows"], r["viewers"]) for r in
              st.groupBy("platform", "cls").agg(F.count(F.lit(1)).alias("rows"),
                                                F.sum("viewer_count").alias("viewers")).collect()]
    top = [r.asDict() for r in
           st.where(F.col("cls").isin(*Q.UNMAPPED))
             .groupBy("platform", "category_id", "cls")
             .agg(F.first("category_name", ignorenulls=True).alias("category_name"),
                  F.count(F.lit(1)).alias("rows"), F.sum("viewer_count").alias("viewers"))
             .orderBy(F.desc("viewers")).limit(15).collect()]
    st.unpersist()
    checks = {
        "stream_viewers": (SV, [f"stream_viewers/{p}" for p in PLATFORMS],
                           dict(keys=["platform", "stream_id"], times=["polled_at"], optional_times=["started_at"],
                                nullable=["category_id", "viewer_count"])),
        "player_counts": (PC, ["player_counts"], dict(keys=["app_id"], times=["polled_at"], nullable=["player_count"])),
        "prices": (PR, ["prices"], dict(keys=["app_id"], times=["polled_at"], optional_times=["discount_end_at"],
                                        nullable=["final"])),
        "reviews": (RV, ["reviews"], dict(keys=["app_id", "recommendation_id"], times=["timestamp_created", "polled_at"],
                                          nullable=["voted_up"])),
        "user_events": (UE, ["user_events"], dict(keys=["event_id", "session_id", "type"], cast_times=["created_at"],
                                                  nullable=["app_id"])),
    }
    totals, fails, empty = {}, {}, {}
    for name, (schema, sources, rule) in checks.items():
        df = read_checked(spark, schema, sources, dt)
        totals[name], fails[name], empty[name] = bad_rows(df, **rule)
        df.unpersist()
    return Q.summarize(groups, fails, totals, top, empty)


def user_events(raw, dt):
    """/clean/user_events: created_at의 한국 날짜가 dt인 것, event_id로 한 번만. created_at은 시각 (UTC)."""
    return (raw.where(F.col("event_id").isNotNull() & F.col("type").isNotNull())
            .withColumn("created_at", F.col("created_at").cast("timestamp"))
            .where(F.to_date(F.from_utc_timestamp("created_at", "Asia/Seoul")) == F.lit(dt).cast("date"))
            .dropDuplicates(["event_id"])
            .withColumn("app_id", F.col("app_id").cast("int"))
            .withColumn("dt", F.lit(dt).cast("date")))


def around(dt):
    from datetime import date, timedelta
    d = date.fromisoformat(dt)
    return [(d + timedelta(days=i)).isoformat() for i in (-1, 0, 1)]


def game_daily(sv, pc, pr, cycles, dt, rv_day=None):
    """정제된 표들로 game_daily (dt 빼고)를 만든다."""
    # 바퀴마다 게임별 시청자 합 → 플랫폼별 평균 (돈 바퀴 수로 나눔)·최고
    per_cycle = (sv.where(F.col("app_id").isNotNull())
                 .join(F.broadcast(cycles.select("platform", "polled_at")), ["platform", "polled_at"])
                 .groupBy("app_id", "platform", "polled_at").agg(F.sum("viewer_count").alias("v")))
    n = cycles.groupBy("platform").agg(F.countDistinct("polled_at").alias("n"))
    viewers = (per_cycle.groupBy("app_id", "platform").agg(F.sum("v").alias("total"), F.max("v").alias("peak"))
               .join(F.broadcast(n), "platform")
               .withColumn("avg", F.col("total") / F.col("n")))
    wide = viewers.groupBy("app_id").pivot("platform", PLATFORMS).agg(F.first("avg").alias("avg"),
                                                                      F.first("peak").alias("peak"))
    players = pc.groupBy("app_id").agg(F.avg("player_count").alias("players_avg"),
                                       F.max("player_count").cast("int").alias("players_peak"))
    prices = pr.groupBy("app_id").agg(F.min("final").cast("int").alias("min_price_krw"),
                                      F.max("discount_pct").alias("max_discount_pct"))
    apps = (sv.where(F.col("app_id").isNotNull()).select("app_id")
            .union(pc.select("app_id")).union(pr.select("app_id")))
    out_cols = ["new_reviews", "positive_ratio"]
    if rv_day is not None:
        revs = rv_day.groupBy("app_id").agg(F.count("*").cast("int").alias("new_reviews"),
                                            F.avg(F.col("voted_up").cast("double")).alias("positive_ratio"))
        apps = apps.union(rv_day.select("app_id"))
    apps = apps.distinct()
    out = apps.join(wide, "app_id", "left").join(players, "app_id", "left").join(prices, "app_id", "left")
    if rv_day is not None:
        out = out.join(revs, "app_id", "left")
    else:
        out = out.withColumn("new_reviews", F.lit(None).cast("int")).withColumn("positive_ratio", F.lit(None).cast("double"))
    ran = {r["platform"]: r["n"] for r in n.collect()}
    cols = [F.col("app_id").cast("int").alias("app_id")]
    for p in PLATFORMS:
        if ran.get(p):   # 수집기가 돈 플랫폼: 방송이 없던 게임은 0
            cols += [F.coalesce(F.col(f"{p}_avg"), F.lit(0.0)).alias(f"viewers_avg_{p}"),
                     F.coalesce(F.col(f"{p}_peak"), F.lit(0)).cast("int").alias(f"viewers_peak_{p}")]
        else:            # 하루 내내 안 돈 플랫폼: 모름
            cols += [F.lit(None).cast("double").alias(f"viewers_avg_{p}"),
                     F.lit(None).cast("int").alias(f"viewers_peak_{p}")]
    cols += [F.col("players_avg"), F.col("players_peak"),
             F.col("new_reviews"), F.col("positive_ratio"),
             F.col("min_price_krw"), F.col("max_discount_pct")]
    return out.select(*cols)


def main(dt):
    spark = (SparkSession.builder.appName(f"daily-clean {dt}")
             .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    day = F.lit(dt).cast("date")

    cmap_all = category_map(spark).cache()
    cmap = cmap_all.where(F.col("is_game") & F.col("app_id").isNotNull()).select("platform", "category_id", "app_id")
    sv_raw = read(spark, SV, [f"stream_viewers/{p}" for p in PLATFORMS], dt)
    sv = (sv_raw.dropDuplicates(["platform", "stream_id", "polled_at"])
          .withColumn("polled_at", ts("polled_at")).withColumn("started_at", ts("started_at"))
          .join(F.broadcast(cmap), ["platform", "category_id"], "left")
          .withColumn("dt", day).cache())
    pc_raw = read(spark, PC, ["player_counts"], dt)
    pc = (pc_raw.where(F.col("app_id").isNotNull()).dropDuplicates(["app_id", "polled_at"])
          .withColumn("polled_at", ts("polled_at")).withColumn("dt", day).cache())
    pr_raw = read(spark, PR, ["prices"], dt)
    pr = (pr_raw.where(F.col("app_id").isNotNull()).dropDuplicates(["app_id", "polled_at"])
          .withColumn("polled_at", ts("polled_at")).withColumn("discount_end_at", ts("discount_end_at"))
          .withColumn("dt", day).cache())
    lg = read(spark, LG, ["collection_log"], dt)
    cycles = (lg.where((F.col("status") == "ok") & F.col("source").startswith("stream_viewers/"))
              .select(F.regexp_extract("source", r"stream_viewers/(\w+)", 1).alias("platform"),
                      ts("polled_at").alias("polled_at")).distinct().cache())

    rv_raw = read_all(spark, RV, "reviews")
    rv = (rv_raw.where(F.col("app_id").isNotNull() & F.col("recommendation_id").isNotNull())
          .dropDuplicates(["recommendation_id"])
          .withColumn("timestamp_created", ts("timestamp_created")).withColumn("polled_at", ts("polled_at"))
          .withColumn("dt", F.to_date(F.from_utc_timestamp("timestamp_created", "Asia/Seoul"))).cache())
    rv_day = rv.where(F.col("dt") == day)

    ue_paths = [p for d in around(dt) for p in raw_paths(spark, ["user_events"], d)]
    ue_raw = spark.read.schema(UE).json(ue_paths) if ue_paths else spark.createDataFrame([], UE)
    ue = user_events(ue_raw, dt).cache()

    write(sv, "stream_viewers")
    write(ue, "user_events")
    write(rv, "reviews")
    write(pc, "player_counts")
    write(pr, "prices")
    gd = game_daily(sv, pc, pr, cycles, dt, rv_day).withColumn("dt", day).cache()
    write(gd, "game_daily")

    counts = {"dt": dt, "made_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "raw_stream_viewers": sv_raw.count(), "clean_stream_viewers": sv.count(),
              "mapped_stream_viewers": sv.where(F.col("app_id").isNotNull()).count(),
              "raw_player_counts": pc_raw.count(), "clean_player_counts": pc.count(),
              "raw_prices": pr_raw.count(), "clean_prices": pr.count(),
              "ok_cycles": {r["platform"]: r["n"] for r in
                            cycles.groupBy("platform").agg(F.count("*").alias("n")).collect()},
              "raw_reviews_all": rv_raw.count(), "clean_reviews_all": rv.count(), "reviews_on_dt": rv_day.count(),
              "game_daily": gd.count(), "raw_user_events_3days": ue_raw.count(), "clean_user_events": ue.count(),
              "quality": quality(spark, sv_raw, cmap_all, dt)}
    spark.createDataFrame([(json.dumps(counts, ensure_ascii=False),)], ["value"]) \
        .coalesce(1).write.mode("overwrite").text(f"{HDFS}/checks/daily_clean/dt={dt}")
    print("건수", json.dumps({k: v for k, v in counts.items() if k != "quality"}, ensure_ascii=False))
    for line in Q.lines(counts["quality"]):
        print("가공이 빈 건수", line)
    spark.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dt", required=True, help="한국 날짜 YYYY-MM-DD")
    main(ap.parse_args().dt)
