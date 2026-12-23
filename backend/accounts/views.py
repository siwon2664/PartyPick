"""아이디·비밀번호 계정 API. 비밀번호는 Django 기본 방식 (PBKDF2 해시)으로만 저장한다.

GET  /api/v1/account          → {"user": null} 또는 {"user": {"username", "steam_profile"}}. CSRF 쿠키도 여기서 받는다
POST /api/v1/account/signup   {"username", "password"}  → 만들고 바로 로그인
POST /api/v1/account/login    {"username", "password"}
POST /api/v1/account/logout
POST /api/v1/account/steam    {"steam_profile": "https://steamcommunity.com/id/이름" | "7656…" | ""}  (빈 값 = 지우기)
GET  /api/v1/account/friends?profile=…  → 그 스팀 프로필의 친구 목록 (12/23). profile이 없으면 로그인한 계정에 등록한 프로필.
                               로그인하지 않아도 된다 (추천 '나' 칸에 넣은 값). 추천 화면에서 친구 칸에 골라 넣는다

POST는 쿠키 csrftoken 값을 X-CSRFToken 헤더로 보내야 한다 (로그인 세션을 남이 대신 쓰지 못하게).
"""
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from recommend import limits

from .models import Profile

log = logging.getLogger(__name__)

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
    if not limits.take_signup(request):
        return bad("오늘은 더 가입할 수 없어요. 내일 다시 시도해 주세요", 429)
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
    username = str(b.get("username", "")).strip()
    if not limits.take_login(request, username):
        return bad("로그인을 여러 번 틀렸어요. 10분 뒤에 다시 시도해 주세요", 429)
    user = authenticate(request, username=username, password=str(b.get("password", "")))
    if user is None:
        return bad("아이디나 비밀번호가 맞지 않아요", 401)   # 어느 쪽이 틀렸는지는 알려 주지 않는다
    limits.forget_login(request, username)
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


# ---------- 12/23: 스팀 친구 목록 ----------
# 친구의 스팀 번호는 DB·로그에 남기지 않는다 (화면에 보내고 이 프로세스 메모리에만 5분 둔다).
# 친구 목록이 비공개면 스팀이 401을 준다 → status "friends_private"

STEAM_API = "https://api.steampowered.com"
FRIENDS_TTL = 300
_friends_cache = {}   # 프로필 글자 → (만든 시각, 응답)


def _steam(path, **params):
    from reco.env import env
    url = f"{STEAM_API}{path}?" + urllib.parse.urlencode({"key": env("STEAM_API_KEY"), "format": "json", **params})
    return json.load(urllib.request.urlopen(url, timeout=10))   # 주소에 키가 있어 오류 메시지에 주소를 남기지 않는다


def _friend_list(steamid):
    """→ 친구 steamid64 목록. 친구 목록 비공개면 None."""
    try:
        r = _steam("/ISteamUser/GetFriendList/v1/", steamid=steamid, relationship="friend")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None
        raise
    return [f["steamid"] for f in r.get("friendslist", {}).get("friends", [])]


STATE = {0: "offline", 1: "online", 2: "online", 3: "online", 4: "online", 5: "online", 6: "online"}


def _summaries(ids):
    """GetPlayerSummaries는 한 번에 100명까지."""
    out = []
    for i in range(0, len(ids), 100):
        r = _steam("/ISteamUser/GetPlayerSummaries/v2/", steamids=",".join(ids[i:i + 100]))
        out += r.get("response", {}).get("players", [])
    return out


def build_friends(steam_profile):
    from recommend import steam as S
    me_id = S.resolve(steam_profile)
    ids = _friend_list(me_id)
    if ids is None:
        return {"data": [], "meta": {"status": "friends_private", "count": 0}}
    people = []
    for p in _summaries(ids):
        game = p.get("gameextrainfo")
        people.append({
            "steam_id": p["steamid"], "name": p.get("personaname") or "이름 없음", "avatar": p.get("avatarmedium"),
            "state": "in_game" if game else STATE.get(p.get("personastate", 0), "online"),
            "game": game,
            "public": p.get("communityvisibilitystate") == 3,   # 3 = 공개. 아니면 추천에 쓸 보유 게임을 못 읽는다
        })
    order = {"in_game": 0, "online": 1, "offline": 2}
    people.sort(key=lambda x: (order[x["state"]], not x["public"], x["name"].lower()))
    return {"data": people, "meta": {"status": "ok", "count": len(people)}}


@require_GET
def friends(request):
    text = str(request.GET.get("profile", "")).strip()
    if not text and request.user.is_authenticated:
        p = Profile.objects.filter(user=request.user).first()
        text = p.steam_profile if p else ""
    if not text:
        return JsonResponse({"data": [], "meta": {"status": "no_profile", "count": 0}})
    if len(text) > 200 or not STEAM.fullmatch(text):
        return bad("스팀 프로필 주소나 ID 모양이 아니에요. 예: https://steamcommunity.com/id/이름")
    hit = _friends_cache.get(text)
    if hit and time.time() - hit[0] < FRIENDS_TTL:
        return JsonResponse(hit[1], json_dumps_params={"ensure_ascii": False})
    if not limits.take_friends(request):
        return bad("오늘 불러올 수 있는 친구 목록 횟수를 넘었어요. 친구 ID를 직접 넣어 주세요", 429)
    from recommend.steam import SteamError
    try:
        out = build_friends(text)
    except SteamError as e:
        return bad(str(e), 400)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
        log.warning("스팀 친구 목록 실패: %s %s", type(e).__name__, getattr(e, "code", ""))
        return JsonResponse({"error": {"code": "STEAM_UNAVAILABLE", "message": "스팀 친구 목록을 불러오지 못했어요"}}, status=503)
    if len(_friends_cache) > 1000:   # 메모리가 끝없이 늘지 않게 오래된 것부터 비운다
        for k in sorted(_friends_cache, key=lambda k: _friends_cache[k][0])[:500]:
            del _friends_cache[k]
    _friends_cache[text] = (time.time(), out)
    return JsonResponse(out, json_dumps_params={"ensure_ascii": False})
