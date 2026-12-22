"""파티 추천 API.

POST /api/recommend/party/
{
  "members": ["76561198...", "https://steamcommunity.com/id/이름", ...],   # 1~8명
  "filters": {"korean": true, "max_price": 20000, "free_only": false, "players": 4,
              "tags": ["협동"], "exclude_tags": ["공포"]},
  "k": 10,
  "reasons": true
}
members가 1명이면(개인 추천) 게임마다 top_pct·rank(조건 필터 전 전체 후보 중 상위 몇 %·몇 위)와
backlog(덜 해본 보유 게임 최대 5개)를 더 돌려준다.
members 원소 대신 {"owned": [{"app_id": 730, "playtime_forever": 600}, ...]}를 넣으면 스팀 조회 없이 추천한다 (테스트·데모용).

POST /api/recommend/parse/   {"query": "넷이서 할 만원 이하 협동 게임"}  → 위 filters 형식
화면에서 변환된 조건을 보여 주고 사용자가 고친 뒤 party에 넘기는 흐름이라 두 API로 나눴다.

POST /api/recommend/profile/ {"profile": "https://steamcommunity.com/id/이름"}  → {"nickname": "스팀 이름"} (입력칸 표시용)
"""
import hashlib
import json
import logging
from functools import lru_cache

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from reco.llm import Reranker, parse_query
from reco.methods import Recommender

from . import limits, steam

log = logging.getLogger(__name__)
MAX_MEMBERS = 8


@lru_cache(1)
def recommender() -> Recommender:      # 데이터를 읽는 데 몇 초 걸려서 서버마다 한 번만 만든다
    return Recommender()


@lru_cache(1)
def reranker() -> Reranker:
    return Reranker()


def bad(msg: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": msg}, status=status, json_dumps_params={"ensure_ascii": False})


def _member(rec: Recommender, m):
    """→ ((apps, weights), 응답용 정보)"""
    if isinstance(m, dict) and isinstance(m.get("owned"), list):
        steamid = None
        owned = [(int(g["app_id"]), int(g.get("playtime_forever", 0))) for g in m["owned"]]
    elif isinstance(m, str):
        steamid = steam.resolve(m)
        owned = steam.owned_games(steamid)
    else:
        raise ValueError("members에는 스팀 ID·주소 문자열이나 {owned: [...]}를 넣어 주세요")

    apps = np.array([a for a, _ in owned], dtype=np.int64)
    minutes = [p for _, p in owned]
    hidden = bool(owned) and not any(minutes)     # 플레이 시간 비공개: 보유 여부만 중간 가중치로 쓴다
    w = np.full(len(apps), 0.5) if hidden else rec.weights(apps, minutes)
    return (apps, w), {"steam_id": steamid, "game_count": len(owned),
                       "status": "private" if not owned else "playtime_hidden" if hidden else "ok"}


def _games(rec: Recommender, ids, reasons=None) -> list[dict]:
    meta = rec.meta.set_index("app_id").loc[list(ids)]
    return [{
        "app_id": int(a), "name": g["name"], "header_image": g.header_image,
        "tags": list(g.tags_ko)[:5] if g.tags_ko is not None else [],
        "max_players": None if pd.isna(g.max_players) else int(g.max_players),
        "price_krw": None if pd.isna(g.price_krw) else int(g.price_krw),
        "is_free": not pd.isna(g.is_free) and bool(g.is_free),
        "korean": not pd.isna(g.korean) and bool(g.korean),
        "reason": (reasons or {}).get(a, ""),
    } for a, g in meta.iterrows()]


@csrf_exempt
@require_POST
def party(request):
    try:
        body = json.loads(request.body)
        members = body["members"]
        assert isinstance(members, list) and 1 <= len(members) <= MAX_MEMBERS
        f = body.get("filters") or {}
        k = int(body.get("k", 10))
        assert 1 <= k <= 20
        max_price = None if f.get("max_price") is None else int(f["max_price"])
        players = max(len(members), int(f.get("players") or 0))
        tags, exclude_tags = list(f.get("tags") or []), list(f.get("exclude_tags") or [])
        assert all(isinstance(t, str) for t in tags + exclude_tags)
    except (ValueError, KeyError, TypeError, AssertionError):
        return bad(f"요청 형식을 확인해 주세요: members는 1~{MAX_MEMBERS}명, k는 1~20")

    if not limits.take_profiles(request, sum(isinstance(m, str) for m in members)):
        return bad("오늘 조회할 수 있는 프로필 수를 넘었어요. 내일 다시 시도해 주세요", 429)

    rec = recommender()
    try:
        parsed = [_member(rec, m) for m in members]
    except steam.SteamError as e:
        return bad(str(e), 502 if "연결" in str(e) else 400)
    except (ValueError, KeyError, TypeError) as e:
        return bad(str(e))
    inputs, info = [p[0] for p in parsed], [p[1] for p in parsed]

    allowed = rec.allowed(players=players, korean=bool(f.get("korean")),
                          max_price=max_price, free_only=bool(f.get("free_only")),
                          tags=tags, exclude_tags=exclude_tags)
    ids = list(rec.party(inputs, k=k, allowed=allowed))

    reasons = {}
    # 모두 비공개면 근거가 없어 LLM이 플레이 기록을 지어내므로 이유를 쓰지 않는다
    if body.get("reasons", True) and ids and any(m["status"] != "private" for m in info) \
            and limits.take_llm():
        try:                                   # 이유는 덤이라 LLM이 실패해도 추천은 돌려준다
            reasons = dict(reranker().rerank(inputs, ids, k=k, mode="reason"))
        except Exception:
            log.exception("LLM 추천 이유 생성 실패")

    games = _games(rec, ids, reasons)
    out = {"members": info, "games": games}
    if len(inputs) == 1:                       # 개인 추천: 상위 % 와 덜 해본 보유 게임을 덧붙인다
        pct, backlog = rec.solo_extras(*inputs[0], ids, allowed=allowed)
        for g, p in zip(games, pct):
            g["top_pct"] = round(float(p) * 100, 3)
            g["rank"] = round(float(p) * len(rec.cand_ids))     # 상위권은 %보다 등수가 읽기 쉽다
        out["backlog"] = _games(rec, backlog)
    return JsonResponse(out, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
@require_POST
def parse(request):
    try:
        query = json.loads(request.body)["query"].strip()
        assert 1 <= len(query) <= 300
    except (ValueError, KeyError, TypeError, AttributeError, AssertionError):
        return bad("query에 300자 이하 검색 문장을 넣어 주세요")
    if not limits.take_llm():
        return bad("오늘 문장 검색 횟수를 다 썼어요. 조건을 직접 골라 주세요", 429)
    try:
        filters = parse_query(query)
    except Exception:
        log.exception("자연어 검색 변환 실패")
        return bad("검색 문장을 해석하지 못했어요. 잠시 후 다시 시도해 주세요", 502)
    return JsonResponse({"query": query, "filters": filters}, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
@require_POST
def profile(request):
    try:
        text = json.loads(request.body)["profile"].strip()
        assert 1 <= len(text) <= 200
    except (ValueError, KeyError, TypeError, AttributeError, AssertionError):
        return bad("profile에 스팀 프로필 주소나 ID를 넣어 주세요")
    key = "name:" + hashlib.sha256(text.encode()).hexdigest()
    name = cache.get(key)
    if name is None:
        if not limits.take_name():
            return bad("오늘 조회할 수 있는 프로필 수를 넘었어요", 429)
        try:
            name = steam.nickname(steam.resolve(text))
        except steam.SteamError as e:
            return bad(str(e), 502 if "연결" in str(e) else 404)
        cache.set(key, name, limits.DAY)
    return JsonResponse({"nickname": name}, json_dumps_params={"ensure_ascii": False})
