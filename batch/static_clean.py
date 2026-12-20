"""Spark: 팀 공유 데이터로 /clean의 games_dim, owned_games, coplay를 만든다 (README 3.7 계약 ③, B → A).

    python -X utf8 -m batch.static_clean upload               # data/ → /raw/static/{dataset}/v=YYYYMMDD/ (없을 때만)
    spark-submit --master local[2] batch/static_clean.py --dt 2026-12-20 --v 20261216
    python -X utf8 -m batch.static_clean index --dt 2026-12-20  # /clean/coplay → 색인 coplay-YYYYMMDD, 별칭 coplay

Airflow `static_clean` (손으로 켬)이 위 셋을 차례로 돈다. 보유 게임은 다시 모으지 않으므로 (CLAUDE.md) 한 번 돌리면 된다.
같은 dt로 다시 돌리면 그 파티션을 덮어쓴다.

읽는 것  /raw/static/games, games_text, owned_games (v=공유 데이터를 받은 날)
         /clean/prices (일 배치가 쓴 가격. 있으면 게임마다 가장 최근 값으로 공유 데이터 가격을 바꾼다)
쓰는 것  /clean/games_dim/dt=, /clean/owned_games/dt=, /clean/coplay/dt=, /checks/static_clean/dt=

- games_dim: 계약 열 + 더한 열 `name_en, korean, header_image, price_updated_at` (A의 게임 문서·필터가 씀).
  비율 (positive_ratio, discount_pct)은 0~1. 모르는 값은 null
- owned_games: 플레이 시간은 분. split은 user_hash 앞 8자리로 정한다 (계약 ⑦, reco/make_eval_set.py와 같음)
- coplay: 학습용 사용자의 1시간 이상 플레이로 batch/coplay.py와 같은 규칙. 사용자 × 게임 짝을 그대로 만들면
  18억 쌍이라, 행렬을 한 번 만들어 나눠 주고 A 게임 400개 묶음마다 Spark 작업이 곱셈으로 센다
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

HDFS = os.environ.get("HDFS_URL", "hdfs://namenode:8020")
KST = timezone(timedelta(hours=9))
DATASETS = {  # HDFS 이름: data/ 아래 파일
    "games": "01_games/games.parquet",
    "games_text": "01_games/games_text.parquet",
    "owned_games": "02_owned_internal/owned_games.parquet",
}
VERSION = "20261216"  # 공유 데이터를 받은 날 (압축 안 파일 날짜)
MIN_MINUTES = 60


def today():
    return datetime.now(KST).strftime("%Y-%m-%d")


# ---------- 1. 원본 올리기 (Airflow PythonOperator, Spark 없음) ----------

def upload(v=VERSION, data=None, hdfs=None):
    from collectors.common import ROOT
    data = data or ROOT / "data"
    if hdfs is None:
        from batch.raw_to_hdfs import client
        hdfs = client()
    done = {}
    for name, rel in DATASETS.items():
        path = f"/raw/static/{name}/v={v}/{name}.parquet"
        if hdfs.status(path, strict=False) is not None:
            done[name] = "있음"
            continue
        hdfs.makedirs(path.rsplit("/", 1)[0])
        hdfs.upload(path + ".tmp", str(data / rel), overwrite=True)
        hdfs.rename(path + ".tmp", path)
        done[name] = "올림"
    print(json.dumps(done, ensure_ascii=False))
    return done


# ---------- 2. Spark ----------

def split_col(F, col="user_hash"):
    """계약 ⑦: 앞 8자리를 16진수로 읽어 100으로 나눈 나머지 0~9 test, 10~19 valid, 나머지 train."""
    n = F.conv(F.substring(col, 1, 8), 16, 10).cast("long") % 100
    return F.when(n < 10, "test").when(n < 20, "valid").otherwise("train")


def games_dim(spark, F, games, text, prices, day):
    g = games.select(
        F.col("app_id").cast("int").alias("app_id"), "name", "name_en",
        F.col("tags_ko").alias("tags"), "genres",
        # pandas가 쓴 나노초 시각은 Spark가 못 읽어 정수로 읽고 날짜로 바꾼다 (nanosAsLong)
        F.to_date(F.timestamp_seconds(F.floor(F.col("release_date") / 1_000_000_000))).alias("release_date"),
        F.filter(F.array(*[F.when(F.col(p), F.lit(p)) for p in ("windows", "mac", "linux")]),
                 lambda x: x.isNotNull()).alias("platforms"),
        F.col("supported_languages").alias("languages"),
        "is_free", "online_coop", "online_pvp", "local_multi",
        F.col("max_players").cast("int").alias("max_players"),
        F.col("price_krw").cast("int").alias("price_krw"),
        F.round(F.col("discount_pct") / 100, 4).alias("discount_pct"),
        F.col("review_count").cast("int").alias("review_count"),
        F.round(F.col("percent_positive") / 100, 4).alias("positive_ratio"),
        F.coalesce("is_candidate", F.lit(False)).alias("is_candidate"),
        "korean", "header_image")
    desc = text.select(F.col("app_id").cast("int").alias("app_id"),
                       F.col("short_description_store").alias("description"))
    out = g.join(desc, "app_id", "left").withColumn(
        "price_updated_at", F.when(F.col("price_krw").isNotNull() | F.col("is_free"),
                                   F.lit("2026-12-15T15:00:00Z").cast("timestamp")))  # 공유 데이터 가격 수집이 끝난 때 🔸
    if prices is not None:  # 우리 가격 수집기가 본 가장 최근 값으로 바꾼다
        from pyspark.sql import Window
        w = Window.partitionBy("app_id").orderBy(F.col("polled_at").desc())
        last = (prices.withColumn("r", F.row_number().over(w)).where("r = 1")
                .select(F.col("app_id").cast("int").alias("app_id"), F.col("final").cast("int").alias("p_price"),
                        F.round("discount_pct", 4).alias("p_disc"), F.col("polled_at").alias("p_at")))
        out = (out.join(last, "app_id", "left")
               .withColumn("price_krw", F.when(F.col("p_at").isNotNull(), F.col("p_price")).otherwise(F.col("price_krw")))
               .withColumn("discount_pct", F.when(F.col("p_at").isNotNull(), F.col("p_disc")).otherwise(F.col("discount_pct")))
               .withColumn("price_updated_at", F.coalesce("p_at", "price_updated_at"))
               .drop("p_price", "p_disc", "p_at"))
    cols = ["app_id", "name", "description", "tags", "genres", "release_date", "platforms", "languages", "is_free",
            "online_coop", "online_pvp", "local_multi", "max_players", "price_krw", "discount_pct", "review_count",
            "positive_ratio", "is_candidate", "name_en", "korean", "header_image", "price_updated_at"]
    return out.select(*cols).withColumn("dt", day)


def owned_games(F, own, day):
    return (own.select("user_hash", F.col("app_id").cast("int").alias("app_id"),
                       F.col("playtime_forever").cast("int").alias("playtime_min"),
                       F.col("playtime_2weeks").cast("int").alias("playtime_2weeks_min"),
                       "playtime_known")
            .dropDuplicates(["user_hash", "app_id"])
            .withColumn("split", split_col(F)).withColumn("dt", day))


def coplay(spark, F, own, candidates, day):
    """own (= /clean/owned_games 한 파티션) → coplay 표. 규칙은 batch/coplay.py와 같다."""
    from pyspark.sql import Window
    from batch.coplay import Prepared, COLS
    known = own.where(F.col("playtime_known") & (F.col("split") == "train"))
    users = known.select("user_hash").distinct()
    n_users = users.count()
    played = (known.where(F.col("playtime_min") >= MIN_MINUTES).select("user_hash", "app_id").distinct())
    codes = (played.select("user_hash").distinct()
             .withColumn("u", F.row_number().over(Window.orderBy("user_hash")) - 1))  # 사용자 1.6만 명뿐이라 한 곳에서
    pairs = played.join(codes, "user_hash").select("u", "app_id").toPandas()  # 180만 줄 × 정수 2개
    cand = [r.app_id for r in candidates.collect()]
    prep = Prepared(pairs.u.to_numpy(), pairs.app_id.to_numpy(), n_users, cand)
    chunks = prep.chunks()
    bc = spark.sparkContext.broadcast(prep)

    def run(it):
        p = bc.value
        for i in it:
            for r in p.rows(chunks[i]).itertuples(index=False):
                yield tuple(int(v) if k in ("app_id", "other_app_id", "n_both", "sample") else float(v)
                            for k, v in zip(COLS, r))

    from pyspark.sql import types as T
    schema = T.StructType([T.StructField(c, T.IntegerType() if c in ("app_id", "other_app_id", "n_both", "sample")
                                         else T.DoubleType()) for c in COLS])
    rdd = spark.sparkContext.parallelize(range(len(chunks)), len(chunks)).mapPartitions(run)
    return spark.createDataFrame(rdd, schema).withColumn("dt", day), n_users, len(chunks)


def exists(spark, path):
    jvm = spark._jvm
    fs = jvm.org.apache.hadoop.fs.FileSystem.get(jvm.java.net.URI(HDFS), spark._jsc.hadoopConfiguration())
    return fs.exists(jvm.org.apache.hadoop.fs.Path(path))


def main(dt, v):
    from pyspark.sql import SparkSession, functions as F
    spark = (SparkSession.builder.appName(f"static-clean {dt}")
             .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.legacy.parquet.nanosAsLong", "true")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    day = F.lit(dt).cast("date")
    raw = {n: spark.read.parquet(f"{HDFS}/raw/static/{n}/v={v}") for n in DATASETS}
    prices = (spark.read.parquet(f"{HDFS}/clean/prices").where(F.col("dt") <= day)
              if exists(spark, f"{HDFS}/clean/prices") else None)

    gd = games_dim(spark, F, raw["games"], raw["games_text"], prices, day)
    gd.write.mode("overwrite").partitionBy("dt").parquet(f"{HDFS}/clean/games_dim")
    og = owned_games(F, raw["owned_games"], day)
    og.write.mode("overwrite").partitionBy("dt").parquet(f"{HDFS}/clean/owned_games")

    # 쓴 것을 다시 읽어 coplay를 만든다 (/clean/owned_games가 A와 같은 입력이 되게)
    own = spark.read.parquet(f"{HDFS}/clean/owned_games").where(F.col("dt") == day)
    gdim = spark.read.parquet(f"{HDFS}/clean/games_dim").where(F.col("dt") == day)
    cp, n_users, n_chunks = coplay(spark, F, own, gdim.where("is_candidate").select("app_id"), day)
    cp.write.mode("overwrite").partitionBy("dt").parquet(f"{HDFS}/clean/coplay")

    cp_out = spark.read.parquet(f"{HDFS}/clean/coplay").where(F.col("dt") == day)
    checks = {
        "dt": dt, "v": v,
        "raw_games": raw["games"].count(), "clean_games_dim": gdim.count(),
        "clean_candidates": gdim.where("is_candidate").count(),
        "games_price_from_collector": gdim.where(F.col("price_updated_at") > F.lit("2026-12-16").cast("timestamp")).count(),
        "raw_owned_games": raw["owned_games"].count(), "clean_owned_games": own.count(),
        "split_users": {r["split"]: r["n"] for r in own.groupBy("split").agg(F.countDistinct("user_hash").alias("n")).collect()},
        "coplay_train_users": n_users, "coplay_chunks": n_chunks,
        "clean_coplay": cp_out.count(), "coplay_games": cp_out.select("app_id").distinct().count(),
    }
    print(json.dumps(checks, ensure_ascii=False))
    (spark.createDataFrame([(json.dumps(checks, ensure_ascii=False),)], ["value"])
     .coalesce(1).write.mode("overwrite").text(f"{HDFS}/checks/static_clean/dt={dt}"))
    spark.stop()


# ---------- 3. 색인 (Airflow PythonOperator) ----------

def read_clean(table, dt, hdfs=None):
    """HDFS /clean/{table}/dt= 의 Parquet를 pandas로 (Spark 없이, WebHDFS)."""
    import io
    import pandas as pd
    if hdfs is None:
        from batch.raw_to_hdfs import client
        hdfs = client()
    base = f"/clean/{table}/dt={dt}"
    frames = []
    for name in sorted(hdfs.list(base)):
        if name.endswith(".parquet"):
            with hdfs.read(f"{base}/{name}") as f:
                frames.append(pd.read_parquet(io.BytesIO(f.read())))
    if not frames:
        raise RuntimeError(f"{base}에 Parquet 없음")
    return pd.concat(frames, ignore_index=True)


def index(dt):
    import numpy as np
    from batch.coplay import load_index, typed
    table = typed(read_clean("coplay", dt))
    score = table.pct * np.log2(table.lift)  # 같은 게임 안에서는 batch/coplay.py와 같은 점수 순
    table = table.assign(_s=score).sort_values(["app_id", "_s"], ascending=[True, False], kind="stable").drop(columns="_s")
    print(f"/clean/coplay dt={dt}: {len(table):,}행, 게임 {table.app_id.nunique():,}개")
    rc = load_index(table, datetime.now(timezone.utc))
    if rc:
        raise RuntimeError("coplay 색인 실패")
    return rc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", nargs="?", default="spark", choices=["upload", "spark", "index"])
    ap.add_argument("--dt", default=today())
    ap.add_argument("--v", default=VERSION)
    a = ap.parse_args()
    if a.step == "upload":
        upload(a.v)
    elif a.step == "index":
        index(a.dt)
    else:
        main(a.dt, a.v)
    sys.exit(0)
