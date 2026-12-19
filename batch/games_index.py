"""`games` 색인에 B 필드를 넣는다 (README 3.6 계약 ②). Spark 정제가 생기기 전까지 팀 공유 데이터로 넣는다.

    python -X utf8 -m batch.games_index            # 색인이 없으면 games-v1을 만들고 별칭 games를 건 뒤 전부 넣는다
    python -X utf8 -m batch.games_index --dry-run  # 문서만 만들어 보고 R.E.P.O. 한 건을 보여 준다

- 쓸 때는 `_update` + `doc_as_upsert`만 쓴다. A의 필드(doc_text, doc_vector …)는 보내지 않으므로 지워지지 않는다
- 긍정 비율과 할인율은 공유 데이터에서 0~100이라 100으로 나눠 0~1로 넣는다 (계약 ③)
- 가격은 공유 데이터의 상점 수집값 (12/13~15)이라 price_updated_at을 그 마지막 날로 둔다 🔸.
  1시간 가격 갱신(B Flink)이 생기면 그 값으로 바뀐다
"""

import argparse
import json
import sys
from datetime import datetime, timezone

import pandas as pd
from elasticsearch import helpers

from batch.es import clean, connect, ensure_index
from collectors.common import ROOT, iso_utc

INDEX, ALIAS = "games-v1", "games"
DATA = ROOT / "data" / "01_games"
PRICE_SNAPSHOT_AT = "2026-12-15T15:00:00Z"  # 12/16 00:00 KST. 공유 데이터 가격 수집이 끝난 날 🔸

COLUMNS = ["app_id", "name", "name_en", "is_candidate", "is_free", "release_date", "genres", "tags_ko",
           "online_coop", "online_pvp", "local_multi", "max_players", "review_count", "percent_positive",
           "korean", "supported_languages", "price_krw", "discount_pct", "windows", "mac", "linux", "header_image"]


def platforms(row):
    return [p for p in ("windows", "mac", "linux") if clean(row.get(p)) is True]


def ratio(value):
    v = clean(value)
    return None if v is None else round(v / 100, 4)


def to_doc(row, description, now):
    """공유 데이터 한 줄 → B가 맡은 필드만 담은 문서."""
    name, name_en = clean(row["name"]), clean(row["name_en"])
    aliases = [name_en] if name_en and name and name_en.casefold() != name.casefold() else []
    release = clean(row["release_date"])
    price = clean(row["price_krw"])
    return {
        "app_id": int(row["app_id"]),
        "name": name,
        "name_en": name_en,
        "aliases": aliases,
        "description": clean(description),
        "tags": clean(row["tags_ko"]) or [],
        "genres": clean(row["genres"]) or [],
        "platforms": platforms(row),
        "languages": clean(row["supported_languages"]) or [],
        "release_date": release.strftime("%Y-%m-%d") if release is not None else None,
        "is_free": clean(row["is_free"]),
        "online_coop": clean(row["online_coop"]),
        "online_pvp": clean(row["online_pvp"]),
        "local_multi": clean(row["local_multi"]),
        "max_players": clean(row["max_players"]),
        "review_count": clean(row["review_count"]),
        "positive_ratio": ratio(row["percent_positive"]),
        "header_image": clean(row["header_image"]),
        "korean": clean(row["korean"]),
        "is_candidate": bool(clean(row["is_candidate"])),
        "info_updated_at": now,
        "price_krw": price,
        "discount_pct": ratio(row["discount_pct"]),
        "price_updated_at": PRICE_SNAPSHOT_AT if price is not None or clean(row["is_free"]) else None,
    }


def build_docs(now):
    games = pd.read_parquet(DATA / "games.parquet", columns=COLUMNS)
    text = pd.read_parquet(DATA / "games_text.parquet", columns=["app_id", "short_description_store"])
    desc = dict(zip(text.app_id, text.short_description_store))
    # NaT/NA를 None으로 바꾸기 쉽게 object로
    games = games.astype(object).where(games.notna(), None)
    for row in games.to_dict("records"):
        yield to_doc(row, desc.get(row["app_id"]), now)


def actions(docs):
    for d in docs:
        yield {"_op_type": "update", "_index": ALIAS, "_id": d["app_id"], "doc": d, "doc_as_upsert": True}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    now = iso_utc(datetime.now(timezone.utc))

    if args.dry_run:
        docs = list(build_docs(now))
        repo = next(d for d in docs if d["app_id"] == 3241660)
        print(len(docs), "문서, 후보", sum(d["is_candidate"] for d in docs))
        print(json.dumps(repo, ensure_ascii=False, indent=1))
        return 0

    es = connect()
    ensure_index(es, INDEX, ALIAS, INDEX)
    ok, errors = helpers.bulk(es.options(request_timeout=300), actions(build_docs(now)), chunk_size=2000,
                              raise_on_error=False)
    es.indices.refresh(index=ALIAS)
    print(f"넣음 {ok}건, 실패 {len(errors)}건, 색인 문서 {es.count(index=ALIAS)['count']}건")
    for e in errors[:5]:
        item = e.get("update", {})
        print("  실패", item.get("_id"), (item.get("error") or {}).get("type"))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
