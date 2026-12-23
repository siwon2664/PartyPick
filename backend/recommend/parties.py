"""저장한 파티 (회원용). 파티원·조건·추천 결과를 통째로 두고 다시 보여 준다. 다시 볼 때 추천이나 LLM을 부르지 않는다.

GET    /api/v1/saved-parties       → {"data": [{"id", "name", "members", "filters", "result", "at", "shared"}], "invited": [같은 모양]}
                                     data는 내 파티, invited는 나를 파티원으로 넣고 '파티원에게도 보이기'를 켠 남의 파티. 최근 순
POST   /api/v1/saved-parties       {"name", "members": [{"profile", "nickname"}], "filters", "result", "at", "shared"} → {"data": 저장한 것}
PATCH  /api/v1/saved-parties/<id>  {"name"과 "shared" 중 바꿀 것} → {"data": 바꾼 것}. 내 파티만
DELETE /api/v1/saved-parties/<id>  내 파티는 지우고, 초대받은 파티는 내 목록에서만 숨긴다
로그인해야 한다. 초대는 계정에 등록한 스팀 프로필로 찾는다. 스팀 주소가 본인 것인지는 확인하지 않는다 (스팀 로그인이 없음).
 POST·PATCH·DELETE는 X-CSRFToken 헤더가 필요하다.
"""
import json
import re

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from . import limits, steam
from .models import SavedParty

MAX_PARTIES = 20
MAX_BYTES = 100_000     # 게임 10개와 이유면 10KB 안팎


def error(code, message, status):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def reply(data, status=200):
    return JsonResponse({"data": data}, status=status, json_dumps_params={"ensure_ascii": False})


def _out(p):
    return {**p.data, "id": p.id, "name": p.name, "shared": bool(p.shared_with)}


def _member_ids(data):
    """추천 응답에 들어 있던 파티원의 steamid64. 다시 스팀에 묻지 않는다."""
    ids = [m.get("steam_id") for m in data["result"]["members"] if isinstance(m, dict)]
    return " ".join(i for i in ids[:8] if isinstance(i, str) and re.fullmatch(r"\d{17}", i))


def _my_steamid(user):
    """계정에 등록한 스팀 프로필의 steamid64. 없거나 못 찾으면 None."""
    text = getattr(getattr(user, "profile", None), "steam_profile", "")
    if not text:
        return None
    sid = cache.get(f"steamid:{user.id}:{text}")
    if sid is None:
        try:
            sid = steam.resolve(text)
        except steam.SteamError:
            return None
        cache.set(f"steamid:{user.id}:{text}", sid, limits.DAY)
    return sid


def _invited(user):
    sid = _my_steamid(user)
    if not sid:
        return SavedParty.objects.none()
    return SavedParty.objects.filter(shared_with__contains=sid).exclude(user=user).exclude(hidden_by=user)


def _text(v, n):
    return isinstance(v, str) and 1 <= len(v.strip()) <= n


def _clean(raw):
    """화면이 준 값에서 아는 항목만 남긴다. 모양이 다르면 ValueError."""
    if len(raw) > MAX_BYTES:
        raise ValueError
    b = json.loads(raw)
    if not isinstance(b, dict):
        raise ValueError
    members, result = b.get("members"), b.get("result")
    ok = (_text(b.get("name"), 40) and _text(b.get("at"), 40) and isinstance(b.get("filters"), dict)
          and isinstance(members, list) and 1 <= len(members) <= 8
          and all(isinstance(m, dict) and _text(m.get("profile"), 200)
                  and (m.get("nickname") is None or _text(m["nickname"], 100)) for m in members)
          and isinstance(result, dict) and isinstance(result.get("games"), list) and isinstance(result.get("members"), list))
    if not ok:
        raise ValueError
    return b["name"].strip(), {
        "members": [{"profile": m["profile"].strip(), "nickname": m.get("nickname")} for m in members],
        "filters": b["filters"], "result": result, "at": b["at"]}


@require_http_methods(["GET", "POST"])
def saved_parties(request):
    if not request.user.is_authenticated:
        return error("LOGIN_REQUIRED", "로그인이 필요해요", 401)
    mine = SavedParty.objects.filter(user=request.user)
    if request.method == "GET":
        return JsonResponse({"data": [_out(p) for p in mine.order_by("-id")],
                             "invited": [_out(p) for p in _invited(request.user).order_by("-id")[:MAX_PARTIES]]},
                            json_dumps_params={"ensure_ascii": False})
    try:
        name, data = _clean(request.body)
        shared = json.loads(request.body).get("shared") is True
    except ValueError:
        return error("INVALID_PARTY", "저장할 파티 형식이 맞지 않아요", 400)
    if mine.count() >= MAX_PARTIES:
        return error("TOO_MANY_PARTIES", f"파티는 {MAX_PARTIES}개까지 저장할 수 있어요. 안 쓰는 파티를 지워 주세요", 409)
    return reply(_out(SavedParty.objects.create(user=request.user, name=name, data=data,
                                                shared_with=_member_ids(data) if shared else "")), 201)


@require_http_methods(["PATCH", "DELETE"])
def saved_party(request, party_id):
    if not request.user.is_authenticated:
        return error("LOGIN_REQUIRED", "로그인이 필요해요", 401)
    p = SavedParty.objects.filter(user=request.user, id=party_id).first()
    if p is None and request.method == "DELETE" and (p := _invited(request.user).filter(id=party_id).first()):
        p.hidden_by.add(request.user)
        return reply(None)
    if p is None:
        return error("NOT_FOUND", "저장한 파티가 없어요", 404)
    if request.method == "DELETE":
        p.delete()
        return reply(None)
    try:
        b = json.loads(request.body)
        name, shared = b.get("name", p.name), b.get("shared", bool(p.shared_with))
        if not _text(name, 40) or not isinstance(shared, bool):
            raise ValueError
    except (ValueError, AttributeError):
        return error("INVALID_PARTY", "파티 이름은 1~40자로 해 주세요", 400)
    p.name, p.shared_with = name.strip(), _member_ids(p.data) if shared else ""
    p.save(update_fields=["name", "shared_with"])
    return reply(_out(p))
