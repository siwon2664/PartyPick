"""파티 추천 API.

POST /api/recommend/party/
{
  "members": ["76561198...", "https://steamcommunity.com/id/이름", ...],   # 1~8명
  "filters": {"korean": true, "max_price": 20000, "free_only": false, "players": 4,
              "tags": ["협동"], "exclude_tags": ["공포"]},
  "k": 10,
  "reasons": true        # "later"면 이유 없이 바로 답하고 reasons_id를 준다
}
filters.players를 넣으면 최대 인원을 모르는 게임은 뒤로 간다. 맞는 게임이 없으면 blockers에
"이 조건 하나만 빼면 몇 개"를 준다: [{"condition": "태그 '축구'", "count": 12}]

exclude_apps: [app_id, ...]를 넣으면 그 게임을 빼고 고른다 ("빼고 다시 추천", 최대 200개).
taste: {"tags": 모두가 좋아하는 태그, "together": 둘 이상이 가진 게임 (많이 겹치는 순 50개까지, 12/23 5 → 50), "together_count"}

GET /api/recommend/tags/ → {"tags": [...]} (자동완성), GET /api/recommend/similar/{app_id}/ → {"games": [...]}

POST /api/recommend/reasons/ {"id": reasons_id}  → {"reasons": {"730": "..."}} (한 번만, 10분 안에)

members가 1명이면(개인 추천) 게임마다 top_pct·rank(조건 필터 전 전체 후보 중 상위 몇 %·몇 위)와
backlog(덜 해본 보유 게임 최대 5개)를 더 돌려준다.
members 원소 대신 {"owned": [{"app_id": 730, "playtime_forever": 600}, ...]}를 넣으면 스팀 조회 없이 추천한다 (테스트·데모용).

POST /api/recommend/parse/   {"query": "넷이서 할 만원 이하 협동 게임"}  → 위 filters 형식 + ignored (조건으로 못 담은 말)
화면에서 변환된 조건을 보여 주고 사용자가 고친 뒤 party에 넘기는 흐름이라 두 API로 나눴다.

POST /api/recommend/profile/ {"profile": "https://steamcommunity.com/id/이름"}  → {"steam_id", "nickname": "스팀 이름", "avatar": 사진 주소} (입력칸 표시용. steam_id로 같은 사람인지 본다)
"""
import hashlib
import json
import logging
import uuid
from functools import lru_cache

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from reco.llm import Reranker, parse_query, tag_names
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
        "positive_pct": None if pd.isna(g.percent_positive) or not g.review_count else int(g.percent_positive),
        "reason": (reasons or {}).get(a, ""),
    } for a, g in meta.iterrows()]


def _taste(rec: Recommender, inputs) -> dict:
    owners = pd.Series([a for apps, _ in inputs for a in set(apps.tolist())]).value_counts()
    both = rec.meta[rec.meta.app_id.isin(owners[owners > 1].index)]
    both = both.assign(n=both.app_id.map(owners)).sort_values(["n", "review_count"], ascending=False)
    return {"tags": rec.taste(inputs), "together_count": len(both),
            "together": [{"app_id": int(a), "name": n} for a, n in zip(both.app_id[:50], both["name"][:50])]}


@require_GET
def tags(request):
    return JsonResponse({"tags": list(tag_names())}, json_dumps_params={"ensure_ascii": False})


@require_GET
def similar(request, app_id):
    rec = recommender()
    if app_id not in rec.row.index:
        return JsonResponse({"games": []})
    return JsonResponse({"games": _games(rec, rec.similar(app_id))}, json_dumps_params={"ensure_ascii": False})


def _blockers(rec: Recommender, cond: dict, owned) -> list[dict]:
    """맞는 게임이 0개일 때: 조건을 하나씩만 빼 보고, 게임이 생기는 조건과 그 개수."""
    tries = [(f"인원 {cond['players']}명", {"players": None})] if cond["players"] > 1 else []
    tries += [("한국어 지원", {"korean": False})] if cond["korean"] else []
    tries += [("무료 게임만", {"free_only": False})] if cond["free_only"] else []
    tries += [(f"{cond['max_price']:,}원 이하", {"max_price": None})] if cond["max_price"] is not None else []
    known = set(tag_names())
    for key, label in (("tags", "태그"), ("exclude_tags", "제외 태그")):
        tries += [(f"{label} '{t[:30]}'" + ("" if t in known else " (스팀에 없는 태그)"), {key: [x for x in cond[key] if x != t]})
                  for t in dict.fromkeys(cond[key][:10])]
    free = rec._not_owned(owned)
    counts = [(label, int((rec.allowed(**{**cond, **change}) & free).sum())) for label, change in tries]
    return [{"condition": c, "count": n} for c, n in counts if n or "없는 태그" in c]


@csrf_exempt
@require_POST
def party(request):
    try:
        body = json.loads(request.body)
        members = body["members"]
        assert isinstance(members, list) and 1 <= len(members) <= MAX_MEMBERS
        f = body.get("filters") or {}
        assert isinstance(f, dict)
        k = int(body.get("k", 10))
        assert 1 <= k <= 20
        max_price = None if f.get("max_price") is None else int(f["max_price"])
        players = max(len(members), int(f.get("players") or 0))
        tags, exclude_tags = list(f.get("tags") or []), list(f.get("exclude_tags") or [])
        assert all(isinstance(t, str) for t in tags + exclude_tags)
        skip = [int(a) for a in body.get("exclude_apps") or []]
        assert len(skip) <= 200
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

    cond = {"players": players, "korean": bool(f.get("korean")), "max_price": max_price,
            "free_only": bool(f.get("free_only")), "tags": tags, "exclude_tags": exclude_tags}
    allowed = rec.allowed(**cond) & rec._not_owned(skip)
    # 인원을 직접 고른 때만 인원을 모르는 게임을 뒤로 보낸다
    later = rec.meta.max_players.isna().to_numpy() if f.get("players") and players > 1 else None
    ids = list(rec.party(inputs, k=k, allowed=allowed, later=later))

    reasons = {}
    # 모두 비공개면 근거가 없어 LLM이 플레이 기록을 지어내므로 이유를 쓰지 않는다
    why = body.get("reasons", True) if ids and any(m["status"] != "private" for m in info) else False
    if why and why != "later" and limits.take_llm():
        try:                                   # 이유는 덤이라 LLM이 실패해도 추천은 돌려준다
            reasons = dict(reranker().rerank(inputs, ids, k=k, mode="reason"))
        except Exception:
            log.exception("LLM 추천 이유 생성 실패")

    games = _games(rec, ids, reasons)
    out = {"members": info, "games": games, "taste": _taste(rec, inputs)}
    if why == "later":                         # 추천을 먼저 보여 주고 이유는 reasons에서 따로 쓴다
        out["reasons_id"] = uuid.uuid4().hex
        cache.set("why:" + out["reasons_id"], (inputs, ids), 600)
    if not ids:
        out["blockers"] = _blockers(rec, cond, {a for apps, _ in inputs for a in apps})
    if len(inputs) == 1:                       # 개인 추천: 상위 % 와 덜 해본 보유 게임을 덧붙인다
        pct, backlog = rec.solo_extras(*inputs[0], ids, allowed=allowed)
        for g, p in zip(games, pct):
            g["top_pct"] = round(float(p) * 100, 3)
            g["rank"] = round(float(p) * len(rec.cand_ids))     # 상위권은 %보다 등수가 읽기 쉽다
        out["backlog"] = _games(rec, backlog)
    return JsonResponse(out, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
@require_POST
def reasons(request):
    try:
        key = "why:" + json.loads(request.body)["id"]
        assert len(key) < 60
    except (ValueError, KeyError, TypeError, AssertionError):
        return bad("id를 확인해 주세요")
    saved = cache.get(key)
    cache.delete(key)
    if saved is None:
        return bad("추천을 다시 받아 주세요", 404)
    if not limits.take_llm():
        return bad("오늘 추천 이유를 쓸 수 있는 횟수를 다 썼어요", 429)
    inputs, ids = saved
    try:
        why = reranker().rerank(inputs, ids, k=len(ids), mode="reason")
    except Exception:
        log.exception("LLM 추천 이유 생성 실패")
        return bad("추천 이유를 쓰지 못했어요", 502)
    return JsonResponse({"reasons": {str(a): r for a, r in why}}, json_dumps_params={"ensure_ascii": False})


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
    ignored = filters.pop("ignored", [])
    return JsonResponse({"query": query, "filters": filters, "ignored": ignored}, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
@require_POST
def profile(request):
    try:
        text = json.loads(request.body)["profile"].strip()
        assert 1 <= len(text) <= 200
    except (ValueError, KeyError, TypeError, AttributeError, AssertionError):
        return bad("profile에 스팀 프로필 주소나 ID를 넣어 주세요")
    key = "name:" + hashlib.sha256(text.encode()).hexdigest()
    found = cache.get(key)
    if found is None:
        if not limits.take_name():
            return bad("오늘 조회할 수 있는 프로필 수를 넘었어요", 429)
        try:
            found = steam.summary(steam.resolve(text))
        except steam.SteamError as e:
            return bad(str(e), 502 if "연결" in str(e) else 404)
        cache.set(key, found, 3600)   # 12/23: 하루 → 1시간. 스팀에서 사진·이름을 바꾸면 1시간 안에 반영
    return JsonResponse(found, json_dumps_params={"ensure_ascii": False})
