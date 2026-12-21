"""게임 문서 임베딩 (RAG 검색용 벡터).

    python -X utf8 -m reco.embed      # → data/cache/embed/vectors.npy, ids.npy

대상: 추천 후보 전체 + 1시간 넘게 한 사람이 20명 이상인 게임 (보유 게임으로 취향 벡터를 만들 때 필요).
문서 = 이름 · 장르 · 상위 태그 10개 · 상점 짧은 설명. doc_hash가 같으면 다시 부르지 않는다 (cache/embed/docs.parquet).
"""
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from reco.env import env
from reco.methods import DATA

URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/embeddings"
MODEL = "text-embedding-3-small"
OUT = DATA / "cache/embed"
BATCH = 100


def documents() -> pd.DataFrame:
    g = pd.read_parquet(DATA / "01_games/games.parquet",
                        columns=["app_id", "name", "is_candidate", "genres", "tags_ko"])
    t = pd.read_parquet(DATA / "01_games/games_text.parquet",
                        columns=["app_id", "short_description_store", "short_description_en"])
    own = pd.read_parquet(DATA / "02_owned_internal/owned_games.parquet",
                          columns=["app_id", "playtime_forever", "playtime_known"])
    played = own[own.playtime_known & (own.playtime_forever >= 60)].app_id.value_counts()
    g = g[g.is_candidate | g.app_id.isin(played[played >= 20].index)].merge(t, "left", on="app_id")

    def doc(r):
        parts = [r["name"]]
        if r.genres is not None and len(r.genres):
            parts.append("장르: " + ", ".join(map(str, r.genres)))
        if r.tags_ko is not None and len(r.tags_ko):
            parts.append("태그: " + ", ".join(list(r.tags_ko)[:10]))
        desc = r.short_description_store if isinstance(r.short_description_store, str) else r.short_description_en
        if isinstance(desc, str):
            parts.append(desc[:400])
        return "\n".join(parts)

    g["doc_text"] = g.apply(doc, axis=1)
    g["doc_hash"] = g.doc_text.map(lambda s: hashlib.sha256(s.encode()).hexdigest()[:16])
    return g[["app_id", "doc_text", "doc_hash"]].reset_index(drop=True)


def embed(texts) -> np.ndarray:
    body = json.dumps({"model": MODEL, "input": list(texts)}, ensure_ascii=False).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Authorization": "Bearer " + env("GMS_KEY"), "Content-Type": "application/json"})
    for attempt in range(3):
        try:
            data = json.load(urllib.request.urlopen(req, timeout=120))["data"]
            v = np.array([d["embedding"] for d in sorted(data, key=lambda d: d["index"])], np.float32)
            assert v.shape == (len(texts), 1536)
            return v
        except Exception:
            if attempt == 2:
                raise


def main():
    docs = documents()
    OUT.mkdir(parents=True, exist_ok=True)
    old_path = OUT / "docs.parquet"
    vec = np.zeros((len(docs), 1536), np.float32)
    todo = np.ones(len(docs), bool)
    if old_path.exists():                       # 바뀐 문서만 다시 임베딩
        old = pd.read_parquet(old_path)
        old_vec = np.load(OUT / "vectors.npy")
        pos = pd.Series(np.arange(len(old)), index=old.doc_hash).groupby(level=0).first()
        hit = docs.doc_hash.map(pos)
        ok = hit.notna().to_numpy()
        vec[ok] = old_vec[hit[ok].astype(int)]
        todo = ~ok
    idx = np.flatnonzero(todo)
    print(f"문서 {len(docs)}개, 새로 임베딩 {len(idx)}개")
    chunks = [idx[i:i + BATCH] for i in range(0, len(idx), BATCH)]
    with ThreadPoolExecutor(8) as ex:
        for c, v in zip(chunks, ex.map(lambda c: embed(docs.doc_text.iloc[c]), chunks)):
            vec[c] = v
    np.save(OUT / "vectors.npy", vec)
    docs.to_parquet(old_path)
    print("저장:", OUT)


if __name__ == "__main__":
    main()
