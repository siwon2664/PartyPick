"""LLM 재선택: 점수 방식 상위 20개 중 그룹에 맞는 10개를 LLM이 골라 순서를 정하고 이유를 쓴다.

유명하지 않은 게임은 모델이 모르거나 지어낼 수 있어서, 후보마다 태그·인원·상점 설명을 프롬프트에 넣는다 (RAG).
키는 환경 변수 GMS_KEY. 없으면 ENV_FILE 또는 저장소 루트의 .env에서 읽는다.
같은 프롬프트의 응답은 data/cache/llm/에 저장해 다시 부르지 않는다 (비용·재현성).
"""
import hashlib
import json
import os
import urllib.request
from pathlib import Path

import pandas as pd

from reco.methods import DATA

URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions"
MODEL = os.environ.get("LLM_MODEL", "gpt-4.1-mini")
CACHE = DATA / "cache/llm"
SYSTEM = ("너는 친구들이 함께 할 스팀 멀티플레이 게임을 골라 주는 추천가다. "
          "그룹원 모두가 즐길 수 있는지를 가장 중요하게 본다. 반드시 주어진 후보 안에서만 고른다.")


def _key() -> str:
    if os.environ.get("GMS_KEY"):
        return os.environ["GMS_KEY"]
    env = Path(os.environ.get("ENV_FILE", Path(__file__).resolve().parents[1] / ".env"))
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("GMS_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise RuntimeError("GMS_KEY가 없어요")


def chat(messages) -> str:
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": 0,
                       "response_format": {"type": "json_object"}}, ensure_ascii=False)
    path = CACHE / (hashlib.sha256(body.encode()).hexdigest() + ".json")
    if path.exists():
        return path.read_text(encoding="utf-8")
    req = urllib.request.Request(URL, data=body.encode(), headers={
        "Authorization": "Bearer " + _key(), "Content-Type": "application/json"})
    try:
        out = json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"LLM 호출 실패 {e.code}: {e.read()[:300]!r}") from e
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(out, encoding="utf-8")
    return out


class Reranker:
    def __init__(self):
        g = pd.read_parquet(DATA / "01_games/games.parquet",
                            columns=["app_id", "name", "tags_ko", "max_players"]).set_index("app_id")
        t = pd.read_parquet(DATA / "01_games/games_text.parquet",
                            columns=["app_id", "short_description_store"]).set_index("app_id")
        self.games = g.join(t)

    def _game_line(self, a) -> str:
        g = self.games.loc[a]
        tags = ", ".join(list(g.tags_ko)[:8]) if g.tags_ko is not None else ""
        players = f"최대 {int(g.max_players)}명" if pd.notna(g.max_players) else "인원 정보 없음"
        desc = g.short_description_store[:150] if isinstance(g.short_description_store, str) else ""
        return f"- [{a}] {g['name']} | {tags} | {players} | {desc}"

    def _favorites(self, apps, weights, n: int = 8) -> str:
        top = sorted(zip(weights, apps), reverse=True)[:n]
        return ", ".join(self.games.loc[a, "name"] for w, a in top if w > 0 and a in self.games.index)

    def rerank(self, members, candidates, k: int = 10, mode: str = "free"):
        """members: [(apps, weights)], candidates: 점수 순 app_id 목록. → [(app_id, 이유)] k개

        mode
          free   : 후보 20개 중 LLM이 자유롭게 10개를 고르고 순서를 정한다
          keep   : 점수 순서를 기본으로 두고, 확실히 안 맞는 게임만 빼거나 순서를 바꾼다
          reason : 순서는 점수 그대로(상위 k개), LLM은 이유만 쓴다
        """
        people = "\n".join(f"- 그룹원 {i + 1}: {self._favorites(a, w)}" for i, (a, w) in enumerate(members))
        head = f"그룹원별로 다른 사람보다 오래 플레이한 게임이에요.\n{people}\n\n"
        fmt = 'JSON 형식: {"picks": [{"app_id": 123, "reason": "..."}]}'
        why = "이유는 한국어 한 문장으로, 그룹원 취향과 연결해서 써 주세요.\n"
        if mode == "free":
            cands = "\n".join(self._game_line(a) for a in candidates)
            ask = f"그룹원 {len(members)}명이 함께 즐길 게임 {k}개를 잘 맞는 순서로 골라 주세요. "
        elif mode == "keep":
            # 순위를 줄 앞에 두면 LLM이 app_id 대신 순위 숫자를 돌려줘서 줄 끝에 둔다
            cands = "\n".join(f"{self._game_line(a)} | 점수 {i + 1}위" for i, a in enumerate(candidates))
            ask = (f"후보는 그룹원들의 플레이 기록으로 계산한 추천 점수 순서예요. 이 순서는 대체로 정확하니 기본으로 따르고, "
                   f"인원·장르·분위기가 이 그룹에 확실히 안 맞는 게임이 있을 때만 빼거나 뒤로 미뤄서 {k}개를 골라 주세요. "
                   f"잘 모르는 게임이라는 이유로 빼지는 마세요. ")
        else:
            candidates = list(candidates)[:k]
            cands = "\n".join(self._game_line(a) for a in candidates)
            ask = f"아래 {k}개 게임은 이미 이 순서로 추천됐어요. 순서는 바꾸지 말고 게임마다 이 그룹에 추천하는 이유를 써 주세요. "
        prompt = f"{head}후보 게임 [app_id] 이름 | 태그 | 인원 | 설명:\n{cands}\n\n{ask}{why}{fmt}"
        out = json.loads(chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]))

        reasons = {}
        for p in out.get("picks", []):
            try:
                reasons.setdefault(int(p["app_id"]), p.get("reason", ""))
            except (KeyError, TypeError, ValueError):
                pass
        if mode == "reason":
            return [(a, reasons.get(a, "")) for a in candidates]
        picks = [a for a in reasons if a in set(candidates)]
        picks += [a for a in candidates if a not in picks]   # 덜 고르거나 후보 밖을 고르면 점수 순으로 채움
        return [(a, reasons.get(a, "")) for a in picks[:k]]
