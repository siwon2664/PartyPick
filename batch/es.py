"""Elasticsearch 연결과 색인 만들기. 매핑 파일은 infra/elasticsearch/ 에 둔다."""

import json
import math
import os
from pathlib import Path

from elasticsearch import Elasticsearch

from collectors.common import ROOT, load_env

MAPPINGS = Path(os.environ.get("ES_MAPPINGS") or ROOT / "infra" / "elasticsearch")  # Airflow 안에서는 /opt/partypick/es


def connect():
    """.env의 ES_URL, 없으면 (Airflow 컨테이너) 환경 변수, 그것도 없으면 이 컴퓨터."""
    env = load_env() if (ROOT / ".env").exists() else {}
    url = env.get("ES_URL") or os.environ.get("ES_URL") or "http://127.0.0.1:9200"
    return Elasticsearch(url, request_timeout=120)


def mapping(name):
    return json.loads((MAPPINGS / f"{name}.json").read_text("utf-8"))


def ensure_index(es, index, alias, mapping_name):
    """색인이 없으면 매핑 파일로 만들고 별칭을 건다. 이미 있으면 건드리지 않는다 (상대가 넣은 값을 지키려고)."""
    if not es.indices.exists(index=index):
        body = mapping(mapping_name)
        es.indices.create(index=index, settings=body["settings"], mappings=body["mappings"])
    if not es.indices.exists_alias(name=alias, index=index):
        es.indices.put_alias(index=index, name=alias)


def swap_alias(es, alias, new_index):
    """별칭을 new_index 하나로 옮긴다 (한 번에). 예전 색인은 남겨 둔다 (지우기는 사람이 확인하고)."""
    actions = [{"add": {"index": new_index, "alias": alias}}]
    if es.indices.exists_alias(name=alias):
        actions = [{"remove": {"index": old, "alias": alias}} for old in es.indices.get_alias(name=alias)] + actions
    es.indices.update_aliases(actions=actions)


def clean(value):
    """NaN·NA는 None, numpy 값은 파이썬 값으로 (색인에 'NaN' 문자열이 들어가지 않게)."""
    if value is None:
        return None
    if hasattr(value, "tolist"):  # numpy 배열·숫자
        value = value.tolist()
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, list):
        return [clean(v) for v in value if clean(v) is not None]
    try:
        import pandas as pd
        if value is pd.NA or value is pd.NaT:
            return None
    except ImportError:
        pass
    return value
