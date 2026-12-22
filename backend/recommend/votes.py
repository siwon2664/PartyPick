"""파티 투표: 추천 결과로 투표를 시작하면 같은 스팀 프로필을 등록한 파티원에게 사이트에서 바로 보인다.
가입하지 않은 친구는 주소로 들어와 로그인 없이 고른다.

GET  /api/v1/votes                  → {"data": [{"token", "title", "voters", "picked", "mine", "owner"(내 것만)}]} 내가 시작했거나 파티원인 투표.
                                      로그인하지 않았으면 []

POST /api/v1/votes                  {"title", "app_ids": [1~10개], "members": [steamid64]} → {"data": {"token", "owner"}}
                                    members는 로그인했을 때만 쓴다 (모르는 사람이 남의 화면에 투표를 띄우지 못하게)
GET  /api/v1/votes/<token>          → {"data": {"title", "games", "ballots": [{"name", "choices"}], "picked", "closes_at"}}
POST /api/v1/votes/<token>/ballot   {"voter", "name", "choices": {"730": "like" | "nope" | "played"}} (다시 보내면 바뀐다)
POST /api/v1/votes/<token>/pick     {"owner", "app_id" 또는 null}  만든 사람만. 정해지면 투표가 닫히고 null이면 다시 열린다

주소를 아는 사람은 누구나 볼 수 있어서 게임 정보는 서버 것만 쓰고, 이름과 표만 보여 준다. 7일 뒤 닫힌다.
로그인이 없어 한 사람이 브라우저를 바꿔 여러 번 투표하는 것은 막지 못한다. ballot과 pick은 쿠키로 확인하는 것이 없어
CSRF 확인이 필요 없다.
"""
import json
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import limits
from .models import Ballot, Vote
from .parties import _member_ids, _my_steamid, _text, error, reply
from .views import _games, recommender

KEEP = timedelta(days=7)
MAX_VOTERS = 20
VOTES_A_DAY = 500
CHOICES = {"like", "nope", "played"}


def _body(request):
    if len(request.body) > 5000:
        raise ValueError
    b = json.loads(request.body)
    if not isinstance(b, dict):
        raise ValueError
    return b


def _find(token):
    return Vote.objects.filter(token=token, created_at__gt=timezone.now() - KEEP).first()


def _gone():
    return error("NOT_FOUND", "없는 투표이거나 7일이 지나 닫혔어요", 404)


def _out(v):
    return {"title": v.title, "games": _games(recommender(), v.app_ids), "picked": v.picked,
            "ballots": [{"name": b.name, "choices": b.choices} for b in v.ballots.order_by("id")],
            "closes_at": (v.created_at + KEEP).isoformat()}


def _list(user):
    if not user.is_authenticated:
        return []
    who, sid = Q(user=user), _my_steamid(user)
    if sid:
        who |= Q(members__contains=sid)
    rows = Vote.objects.filter(who, created_at__gt=timezone.now() - KEEP).annotate(n=Count("ballots")).order_by("-id")[:10]
    return [{"token": v.token, "title": v.title, "voters": v.n, "picked": v.picked, "mine": v.user_id == user.id,
             **({"owner": v.owner} if v.user_id == user.id else {})} for v in rows]


@require_http_methods(["GET", "POST"])
def votes(request):
    if request.method == "GET":
        return reply(_list(request.user))
    try:
        b = _body(request)
        ids = b.get("app_ids")
        if not (_text(b.get("title"), 40) and isinstance(ids, list) and 1 <= len(ids) <= 10
                and all(type(a) is int for a in ids) and len(set(ids)) == len(ids)
                and set(ids) <= set(recommender().cand_ids.tolist())):
            raise ValueError
    except ValueError:
        return error("INVALID_VOTE", "투표로 만들 게임을 확인해 주세요", 400)
    if not limits._take("votes:all", 1, VOTES_A_DAY):
        return error("TOO_MANY_VOTES", "오늘 만들 수 있는 투표를 다 썼어요", 429)
    who = {}
    if request.user.is_authenticated:
        m = b.get("members")
        who = {"user": request.user, "members": _member_ids({"result": {"members": [{"steam_id": x} for x in m if x]}}) if isinstance(m, list) else ""}
    Vote.objects.filter(created_at__lte=timezone.now() - KEEP).delete()
    v = Vote.objects.create(token=secrets.token_urlsafe(16), owner=secrets.token_urlsafe(16), title=b["title"].strip(), app_ids=ids, **who)
    return reply({"token": v.token, "owner": v.owner}, 201)


@require_GET
def vote(request, token):
    v = _find(token)
    return reply(_out(v)) if v else _gone()


@csrf_exempt
@require_POST
def ballot(request, token):
    v = _find(token)
    if v is None:
        return _gone()
    try:
        b = _body(request)
        c = b.get("choices")
        if not (_text(b.get("voter"), 64) and _text(b.get("name"), 20) and isinstance(c, dict)
                and set(c) <= {str(a) for a in v.app_ids} and all(isinstance(x, str) and x in CHOICES for x in c.values())):
            raise ValueError
    except ValueError:
        return error("INVALID_BALLOT", "이름은 1~20자로 넣어 주세요", 400)
    if v.picked:
        return error("CLOSED", "이미 게임이 정해졌어요", 409)
    with transaction.atomic():
        if not v.ballots.filter(voter=b["voter"]).exists() and v.ballots.count() >= MAX_VOTERS:
            return error("FULL", f"한 투표에는 {MAX_VOTERS}명까지 참여할 수 있어요", 409)
        Ballot.objects.update_or_create(vote=v, voter=b["voter"], defaults={"name": b["name"].strip(), "choices": c})
    return reply(_out(v))


@csrf_exempt
@require_POST
def pick(request, token):
    v = _find(token)
    if v is None:
        return _gone()
    try:
        b = _body(request)
        app_id = b.get("app_id")
        if not isinstance(b.get("owner"), str) or (app_id is not None and (type(app_id) is not int or app_id not in v.app_ids)):
            raise ValueError
    except ValueError:
        return error("INVALID_PICK", "정할 게임을 확인해 주세요", 400)
    if not secrets.compare_digest(b["owner"].encode(), v.owner.encode()):
        return error("NOT_OWNER", "투표를 만든 사람만 정할 수 있어요", 403)
    v.picked = app_id
    v.save(update_fields=["picked"])
    return reply(_out(v))
