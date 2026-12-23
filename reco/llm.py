"""LLM 재선택: 점수 방식 상위 20개 중 그룹에 맞는 10개를 LLM이 골라 순서를 정하고 이유를 쓴다.

유명하지 않은 게임은 모델이 모르거나 지어낼 수 있어서, 후보마다 태그·인원·상점 설명을 프롬프트에 넣는다 (RAG).
키는 GMS_KEY (reco/env.py 참고).
같은 프롬프트의 응답은 data/cache/llm/에 저장해 다시 부르지 않는다 (비용·재현성).
"""
import hashlib
import json
import os
import urllib.request
from functools import lru_cache
from pathlib import Path

import pandas as pd

from reco.env import env
from reco.methods import DATA

GMS = "https://gms.ssafy.io/gmsapi"
# 12/21 gpt-4.1-mini(1회 약 18크레딧) → claude-haiku-5-5(1크레딧). gpt-로 시작하는 이름을 주면 예전 방식으로 부른다
MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
CACHE = DATA / "cache/llm"
SYSTEM = ("너는 친구들이 함께 할 스팀 멀티플레이 게임을 골라 주는 추천가다. "
          "그룹원 모두가 즐길 수 있는지를 가장 중요하게 본다. 반드시 주어진 후보 안에서만 고른다.")
SOLO_SYSTEM = "너는 한 사용자의 플레이 기록을 보고 스팀 게임을 골라 주는 추천가다. 반드시 주어진 후보 안에서만 고른다."


def _request(messages):
    """(주소, 본문, 헤더, 응답에서 글 꺼내는 함수). GMS가 원래 API 모양을 그대로 넘겨 준다"""
    if MODEL.startswith("gpt"):
        body = {"model": MODEL, "messages": messages, "temperature": 0, "response_format": {"type": "json_object"}}
        return (GMS + "/api.openai.com/v1/chat/completions", body, {"Authorization": "Bearer " + env("GMS_KEY")},
                lambda r: r["choices"][0]["message"]["content"])
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    body = {"model": MODEL, "max_tokens": 4000,          # Haiku 5.5는 temperature를 받지 않는다
            "system": system + "\n\n답은 JSON 객체 하나로만 한다. 설명이나 ``` 없이.",
            "messages": [m for m in messages if m["role"] != "system"]}
    return (GMS + "/api.anthropic.com/v1/messages", body, {"x-api-key": env("GMS_KEY"), "anthropic-version": "2023-06-01"},
            lambda r: "".join(c.get("text", "") for c in r["content"]))


def _json_part(text: str) -> str:
    """앞뒤에 말이나 ```가 붙어도 JSON 객체 부분만 남긴다"""
    i, j = text.find("{"), text.rfind("}")
    return text[i:j + 1] if 0 <= i < j else text


def chat(messages) -> str:
    url, body, headers, text = _request(messages)
    data = json.dumps(body, ensure_ascii=False)
    path = CACHE / (hashlib.sha256(data.encode()).hexdigest() + ".json")
    if path.exists():
        return path.read_text(encoding="utf-8")
    req = urllib.request.Request(url, data=data.encode(), headers={**headers, "Content-Type": "application/json"})
    try:
        out = _json_part(text(json.load(urllib.request.urlopen(req, timeout=120))))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"LLM 호출 실패 {e.code}: {e.read()[:300]!r}") from e
    json.loads(out)                      # 깨진 JSON은 저장하지 않는다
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
        names = ", ".join(self.games.loc[a, "name"] for w, a in top if w > 0 and a in self.games.index)
        return names or "기록 없음 (프로필 비공개). 이 그룹원 취향은 추측하지 마세요"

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
            if len(members) > 1:      # 화면에서 "그룹원 1"을 닉네임으로 바꾼다. 이름은 LLM에 보내지 않는다
                why += '그룹원은 "그룹원 1"처럼 번호까지 쓰고, 여러 명이면 "그룹원 1과 그룹원 2"처럼 한 명씩 다 써 주세요.\n'
            cands = "\n".join(self._game_line(a) for a in candidates)
            ask = f"아래 {k}개 게임은 이미 이 순서로 추천됐어요. 순서는 바꾸지 말고 게임마다 이 그룹에 추천하는 이유를 써 주세요. "
        prompt = f"{head}후보 게임 [app_id] 이름 | 태그 | 인원 | 설명:\n{cands}\n\n{ask}{why}{fmt}"
        system = SYSTEM
        if len(members) == 1:     # 개인 추천: 파티용 문구를 사용자 기준으로 바꾼다 (파티 프롬프트·캐시는 그대로)
            system = SOLO_SYSTEM
            prompt = (prompt.replace("그룹원별로 다른 사람보다", "다른 보유자보다").replace("그룹원 1", "사용자")
                      .replace("그룹원", "사용자").replace("이 그룹", "이 사용자"))
        out = json.loads(chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}]))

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


# ── 자연어 검색 → 필터 ──────────────────────────────────────────────
PARSE_SYSTEM = (
    "너는 스팀 게임 검색 문장을 검색 필터 JSON으로 바꾸는 변환기다. 문장에 없는 조건은 지어내지 않는다.\n"
    'JSON 형식: {"players": 정수 또는 null, "korean": true/false, "max_price": 원 단위 정수 또는 null, '
    '"free_only": true/false, "tags": [태그], "exclude_tags": [태그], "ignored": [문장의 일부]}\n'
    "규칙:\n"
    "- players: 같이 할 사람 수. '친구 셋이랑' = 4, '둘이서' = 2. 언급이 없으면 null\n"
    "- korean: 한국어·한글 지원을 원할 때만 true\n"
    "- max_price: '만 원 이하' = 10000, '2만원대' = 29999. 무료만 원하면 free_only를 true로 하고 max_price는 null\n"
    "- tags / exclude_tags: 아래 태그 목록에 있는 이름만 글자 그대로 쓴다. 원하는 것은 tags, '빼고·말고·싫어'는 exclude_tags.\n"
    "  문장에 분명히 나온 장르·분위기만 넣고 최대 3개까지. 목록에 맞는 태그가 없으면 넣지 않는다.\n"
    "- ignored: 위 항목으로 담지 못한 요구를 문장에 나온 말로 짧게 넣는다 (최대 5개, 다 담았으면 []).\n"
    "  플레이 시간, PC 사양, 특정 게임과 비슷한 것, 평점, 출시일은 조건이 없어서 늘 여기에 넣는다. 예: '두 시간 안에 끝나는'\n"
    "태그 목록: {tags}"
)


@lru_cache(1)
def tag_names() -> tuple[str, ...]:
    return tuple(pd.read_parquet(DATA / "01_games/tag_names.parquet").tag_ko)


def parse_query(query: str) -> dict:
    """'4명이서 할 무료 협동 게임' → {"players": 4, "free_only": true, "tags": ["협동"], ..., "ignored": [못 담은 말]}

    LLM 출력은 믿지 않고 형식·범위·태그 이름을 다시 확인한다. 이상한 값은 버린다.
    """
    names = tag_names()
    out = json.loads(chat([{"role": "system", "content": PARSE_SYSTEM.replace("{tags}", ", ".join(names))},
                           {"role": "user", "content": query[:300]}]))

    def num(v, lo, hi):
        try:
            v = int(v)
        except (TypeError, ValueError):
            return None
        return v if lo <= v <= hi else None

    def tags(v):
        return [t for t in dict.fromkeys(v) if t in names][:3] if isinstance(v, list) else []

    f = {"players": num(out.get("players"), 1, 100),
         "korean": out.get("korean") is True,
         "max_price": num(out.get("max_price"), 0, 1_000_000),
         "free_only": out.get("free_only") is True,
         "tags": tags(out.get("tags")),
         "exclude_tags": tags(out.get("exclude_tags"))}
    f["exclude_tags"] = [t for t in f["exclude_tags"] if t not in f["tags"]]
    if f["free_only"]:
        f["max_price"] = None
    ig = out.get("ignored")
    f["ignored"] = [t.strip()[:40] for t in ig if isinstance(t, str) and t.strip()][:5] if isinstance(ig, list) else []
    return f
