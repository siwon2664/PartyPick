"""HDFS /clean/game_daily/dt={dt}를 Elasticsearch `game-daily`에 넣는다 (README 3.6). Airflow `daily_batch`가 부른다.

- 문서 ID app_id-YYYY-MM-DD로 덮어쓴다 (다시 돌려도 같은 결과)
- 이번에 넣지 않은 그날 문서 (예전 실행에만 있던 게임)는 지운다 (loaded_at으로 구분)
- 90일 지난 날짜는 지운다
- 넣은 뒤 그날 문서 수가 Parquet 행 수와 같은지 확인한다 (다르면 실패 → Airflow가 다시 시도)

    python -m batch.load_game_daily --dt 2026-12-19
"""

import argparse
import json
import logging
import math
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("load_game_daily")
INDEX, ALIAS = "game-daily-v1", "game-daily"
KEEP_DAYS = 90
MAPPING = Path(os.environ.get("ES_MAPPINGS", "/opt/partypick/es")) / "game-daily.json"


def clean(v):
    """NaN·numpy 값 → 파이썬 값 (모르는 값은 None)."""
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def int_fields():
    props = json.loads(MAPPING.read_text("utf-8"))["mappings"]["properties"]
    return {k for k, v in props.items() if v["type"] == "integer"}


def game_names(es, ids):
    """app_id → games 색인의 name (Kibana에서 번호 대신 이름을 보려고, 12/20)."""
    out, ids = {}, sorted({int(i) for i in ids})
    for i in range(0, len(ids), 2000):
        r = es.mget(index="games", ids=[str(a) for a in ids[i:i + 2000]], source=["name"])
        out.update({int(d["_id"]): d["_source"].get("name") for d in r["docs"] if d.get("found")})
    return out


def docs(records, dt, loaded_at, ints=(), names=None):
    """pandas는 null이 섞인 정수 열을 실수로 바꾸므로 정수 필드는 int로 되돌린다 (1319565.0 → 1319565)."""
    for r in records:
        d = {k: clean(v) for k, v in r.items() if k != "dt"}
        d = {k: int(v) if k in ints and isinstance(v, float) else v for k, v in d.items()}
        d.update(dt=dt, loaded_at=loaded_at)
        if names is not None:
            d["name"] = names.get(int(d["app_id"]))
        yield {"_index": ALIAS, "_id": f"{d['app_id']}-{dt}", "_source": d}


def ensure(es):
    if not es.indices.exists(index=INDEX):
        body = json.loads(MAPPING.read_text("utf-8"))
        es.indices.create(index=INDEX, settings=body["settings"], mappings=body["mappings"])
    if not es.indices.exists_alias(name=ALIAS, index=INDEX):
        es.indices.put_alias(index=INDEX, name=ALIAS)


def read_parquet(dt, hdfs=None):
    import pandas as pd
    from batch.raw_to_hdfs import client
    hdfs = hdfs or client()
    with tempfile.TemporaryDirectory() as tmp:
        hdfs.download(f"/clean/game_daily/dt={dt}", tmp, overwrite=True)
        files = sorted(Path(tmp).rglob("*.parquet"))
        return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True) if files else pd.DataFrame()


def put_daily_checks(es, dt, hdfs=None):
    """Spark가 남긴 /checks/daily_clean/dt={dt} 건수를 pipeline-checks에 (kind=daily /raw → /clean, kind=quality 가공이 빈 건수)."""
    from batch import pipeline_check as C
    from batch.raw_to_hdfs import client
    hdfs = hdfs or client()
    base = f"/checks/daily_clean/dt={dt}"
    parts = [f for f in (hdfs.list(base, status=False) if hdfs.status(base, strict=False) else []) if f.startswith("part-")]
    if not parts:
        log.warning("Spark 건수 파일이 없음: %s", base)
        return
    with hdfs.read(f"{base}/{parts[0]}", encoding="utf-8") as r:
        counts = json.loads(r.read().splitlines()[0])
    C.ensure(es)
    now = datetime.now(timezone.utc)
    for d in C.daily_doc(counts, now):
        es.index(index=C.ALIAS, id=f"daily-{d['source']}-{dt}", document=d)
    for d in C.quality_docs(counts, now):
        es.index(index=C.ALIAS, id=f"quality-{d['source']}-{dt}", document=d)


def run(dt):
    from elasticsearch import Elasticsearch, helpers
    es = Elasticsearch(os.environ.get("ES_URL", "http://elasticsearch:9200"), request_timeout=120)
    ensure(es)
    df = read_parquet(dt)
    if df.empty:
        raise RuntimeError(f"/clean/game_daily/dt={dt}가 비어 있음")
    loaded_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ok, errors = helpers.bulk(es, docs(df.to_dict("records"), dt, loaded_at, int_fields(),
                                     game_names(es, df["app_id"])), chunk_size=2000, raise_on_error=False)
    if errors:
        raise RuntimeError(f"game-daily 넣기 실패 {len(errors)}건")
    es.indices.refresh(index=ALIAS)
    gone = es.delete_by_query(index=ALIAS, refresh=True, conflicts="proceed", query={"bool": {"filter": [
        {"term": {"dt": dt}}, {"range": {"loaded_at": {"lt": loaded_at}}}]}})["deleted"]
    old = (date.fromisoformat(dt) - timedelta(days=KEEP_DAYS)).isoformat()
    expired = es.delete_by_query(index=ALIAS, refresh=True, conflicts="proceed",
                                 query={"range": {"dt": {"lt": old}}})["deleted"]
    n = es.count(index=ALIAS, query={"term": {"dt": dt}})["count"]
    put_daily_checks(es, dt)
    log.info("game-daily %s: Parquet %d행 → 문서 %d개 (지운 예전 문서 %d, 90일 지난 문서 %d)", dt, len(df), n, gone, expired)
    if n != len(df):
        raise RuntimeError(f"game-daily 문서 수가 다름: Parquet {len(df)}, ES {n}")
    return {"rows": len(df), "docs": n}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("elastic_transport").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--dt", required=True)
    run(ap.parse_args().dt)
