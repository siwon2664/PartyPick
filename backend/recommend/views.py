"""파티 추천 API.

POST /api/recommend/party/
{
  "members": ["76561198...", "https://steamcommunity.com/id/이름", ...],   # 1~8명
  "filters": {"korean": true, "max_price": 20000, "free_only": false, "players": 4},
  "k": 10,
  "reasons": true
}
members 원소 대신 {"owned": [{"app_id": 730, "playtime_forever": 600}, ...]}를 넣으면 스팀 조회 없이 추천한다 (테스트·데모용).
"""
import json
import logging
from functools import lru_cache

import numpy as np
import pandas as pd
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from reco.llm import Reranker
from reco.methods import Recommender

from . import steam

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
    except (ValueError, KeyError, TypeError, AssertionError):
        return bad(f"요청 형식을 확인해 주세요: members는 1~{MAX_MEMBERS}명, k는 1~20")

    rec = recommender()
    try:
        parsed = [_member(rec, m) for m in members]
    except steam.SteamError as e:
        return bad(str(e), 502 if "연결" in str(e) else 400)
    except (ValueError, KeyError, TypeError) as e:
        return bad(str(e))
    inputs, info = [p[0] for p in parsed], [p[1] for p in parsed]

    allowed = rec.allowed(players=players, korean=bool(f.get("korean")),
                          max_price=max_price, free_only=bool(f.get("free_only")))
    ids = list(rec.party(inputs, k=k, allowed=allowed))

    reasons = {}
    if body.get("reasons", True) and ids:
        try:                                   # 이유는 덤이라 LLM이 실패해도 추천은 돌려준다
            reasons = dict(reranker().rerank(inputs, ids, k=k, mode="reason"))
        except Exception:
            log.exception("LLM 추천 이유 생성 실패")

    meta = rec.meta.set_index("app_id").loc[ids]
    games = [{
        "app_id": int(a), "name": g["name"], "header_image": g.header_image,
        "tags": list(g.tags_ko)[:5] if g.tags_ko is not None else [],
        "max_players": None if pd.isna(g.max_players) else int(g.max_players),
        "price_krw": None if pd.isna(g.price_krw) else int(g.price_krw),
        "is_free": not pd.isna(g.is_free) and bool(g.is_free),
        "korean": not pd.isna(g.korean) and bool(g.korean),
        "reason": reasons.get(a, ""),
    } for a, g in meta.iterrows()]
    return JsonResponse({"members": info, "games": games}, json_dumps_params={"ensure_ascii": False})
