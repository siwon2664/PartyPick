"""아이디·비밀번호 계정 API. 비밀번호는 Django 기본 방식 (PBKDF2 해시)으로만 저장한다.

GET  /api/v1/account          → {"user": null} 또는 {"user": {"username", "steam_profile"}}. CSRF 쿠키도 여기서 받는다
POST /api/v1/account/signup   {"username", "password"}  → 만들고 바로 로그인
POST /api/v1/account/login    {"username", "password"}
POST /api/v1/account/logout
POST /api/v1/account/steam    {"steam_profile": "https://steamcommunity.com/id/이름" | "7656…" | ""}  (빈 값 = 지우기)

POST는 쿠키 csrftoken 값을 X-CSRFToken 헤더로 보내야 한다 (로그인 세션을 남이 대신 쓰지 못하게).
"""
import json
import re

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import Profile

USERNAME = re.compile(r"[A-Za-z0-9_]{3,30}")
# recommend/steam.py resolve와 같은 모양만 받는다 (저장할 때는 스팀에 묻지 않음, 추천할 때 확인)
STEAM = re.compile(r"(?:https?://)?steamcommunity\.com/(?:profiles/\d{17}|id/[\w-]+)/?|\d{17}|[\w-]{2,32}")


def bad(msg, status=400):
    return JsonResponse({"error": {"code": "INVALID_ACCOUNT", "message": msg}}, status=status)


def body(request):
    try:
        b = json.loads(request.body or b"{}")
        return b if isinstance(b, dict) else {}
    except ValueError:
        return {}


def me(user):
    if not user.is_authenticated:
        return {"user": None}
    p = Profile.objects.filter(user=user).first()
    return {"user": {"username": user.username, "steam_profile": p.steam_profile if p else ""}}


@require_GET
@ensure_csrf_cookie
def account(request):
    return JsonResponse(me(request.user))


@require_POST
def signup(request):
    b = body(request)
    username, password = str(b.get("username", "")).strip(), str(b.get("password", ""))
    if not USERNAME.fullmatch(username):
        return bad("아이디는 영문·숫자·밑줄 3~30자로 해 주세요")
    User = get_user_model()
    try:
        validate_password(password, User(username=username))
    except ValidationError as e:
        return bad(" ".join(e.messages))
    if User.objects.filter(username__iexact=username).exists():
        return bad("이미 있는 아이디예요", 409)
    try:
        with transaction.atomic():          # 같은 아이디로 동시에 가입할 때
            user = User.objects.create_user(username=username, password=password)
            Profile.objects.create(user=user)
    except IntegrityError:
        return bad("이미 있는 아이디예요", 409)
    login(request, user)
    return JsonResponse(me(user), status=201)


@require_POST
def login_view(request):
    b = body(request)
    user = authenticate(request, username=str(b.get("username", "")).strip(), password=str(b.get("password", "")))
    if user is None:
        return bad("아이디나 비밀번호가 맞지 않아요", 401)   # 어느 쪽이 틀렸는지는 알려 주지 않는다
    login(request, user)
    return JsonResponse(me(user))


@require_POST
def logout_view(request):
    logout(request)
    return JsonResponse({"user": None})


@require_POST
def steam(request):
    if not request.user.is_authenticated:
        return bad("로그인이 필요해요", 401)
    text = str(body(request).get("steam_profile", "")).strip()
    if text and (len(text) > 200 or not STEAM.fullmatch(text)):
        return bad("스팀 프로필 주소나 ID 모양이 아니에요. 예: https://steamcommunity.com/id/이름")
    Profile.objects.update_or_create(user=request.user, defaults={"steam_profile": text})
    return JsonResponse(me(request.user))


# ---------- 12/22 시험: 최근 고른 게임 ----------

def recent_picks(user, limit=5):
    """로그인한 채로 '이 게임으로 할게요'를 누르고 취소하지 않은 게임, 최근 순 (같은 게임은 한 번)."""
    from events.models import UserEvent
    last = {}
    for e in UserEvent.objects.filter(user=user).order_by("created_at"):
        last[(e.run_id, e.app_id)] = e
    picks, seen = [], set()
    for e in sorted(last.values(), key=lambda e: e.created_at, reverse=True):
        if e.type == "final_pick" and e.app_id not in seen:
            seen.add(e.app_id)
            picks.append(e)
    return picks[:limit]


@require_GET
def picks(request):
    if not request.user.is_authenticated:
        return JsonResponse({"data": []})
    rows = recent_picks(request.user)
    names = {}
    try:
        from trends import views as T
        names = T.names([e.app_id for e in rows]) if rows else {}
    except Exception:
        pass   # 이름을 못 읽어도 목록은 준다
    return JsonResponse({"data": [{"app_id": e.app_id, "name": names.get(e.app_id),
                                   "picked_at": e.created_at.isoformat()} for e in rows]},
                        json_dumps_params={"ensure_ascii": False})
