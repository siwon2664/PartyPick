"""Spark가 계산한 "같이 하는 게임" (batch/static_clean.py)을 받아 추천용 파일로 둔다.

    python -X utf8 -m reco.coplay_spark     # 색인 coplay → data/cache/coplay_spark.parquet. 몇 초

Spark 결과 (HDFS /clean/coplay)는 B 컴퓨터의 Elasticsearch 색인 `coplay`로 나와 있다. 추천할 때마다 읽지 않고
파일로 받아 두므로 연결이 끊겨도 추천은 된다. 파일이 없으면 추천은 pandas로 계산한 파일 (batch/coplay.py)을 쓴다.
"""
import pandas as pd
from elasticsearch import Elasticsearch
from elasticsearch.helpers import scan

from reco.env import env
from reco.methods import DATA


def main(data=DATA):
    es = Elasticsearch(env("ES_URL"), request_timeout=30)
    docs = [h["_source"] for h in scan(es, index="coplay", size=500)]
    # pct는 색인에 소수 4자리로 반올림돼 있어 사람 수로 다시 나눈다
    t = pd.DataFrame([(d["app_id"], o["app_id"], o["n_both"] / d["sample"], o["lift"])
                      for d in sorted(docs, key=lambda d: d["app_id"]) for o in d["others"]],
                     columns=["app_id", "other_app_id", "pct", "lift"])
    if len(docs) != es.count(index="coplay")["count"] or len(t) < 500_000 or not (t.lift >= 1).all():
        raise SystemExit(f"받은 값이 이상해서 저장하지 않았어요: 게임 {len(docs):,}개, {len(t):,}행")
    out = data / "cache/coplay_spark.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    t.to_parquet(tmp, index=False)
    tmp.replace(out)
    print(f"{', '.join(es.indices.get_alias(name='coplay').body)}: 게임 {len(docs):,}개, {len(t):,}행 → {out}")
    return t


if __name__ == "__main__":
    main()
