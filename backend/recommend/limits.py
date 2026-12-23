"""공개 주소로 열었을 때의 호출 한도. 처음 쓴 때부터 24시간 동안 센다.

ponytail: 횟수를 서버 메모리에 세서 다시 켜면 0이 되고 프로세스 하나에서만 맞다. 여러 프로세스로 늘리면 CACHES를 Redis로 바꾼다.
"""
import hashlib

from django.core.cache import cache

DAY = 86400
PROFILES_PER_SESSION = 50      # README 5.1
PROFILES_TOTAL = 3000          # 쿠키를 지우고 반복하는 경우를 막는다 (스팀 API는 하루 100,000회)
LLM_TOTAL = 500                # README의 피드백 기간 가정(추천 300 + 자연어 검색 150)보다 조금 크게


# 12/23: 한 사람(IP)이 하루에 할 수 있는 횟수. 발표 때 한 와이파이에서 여럿이 써도 걸리지 않게 넉넉히 잡았다
SIGNUPS_PER_IP = 100
EVENTS_PER_IP = 500            # "이 게임으로 할게요"와 취소
EVENTS_PER_SESSION = 60
FRIENDS_PER_IP = 200           # 스팀 친구 목록 (캐시에 있으면 세지 않는다)
FRIENDS_TOTAL = 3000
LOGIN_WINDOW = 600             # 로그인은 10분 동안 센다
LOGINS_PER_NAME = 10           # 같은 곳에서 한 아이디로 틀린 횟수
LOGINS_PER_IP = 100


def _take(key: str, n: int, limit: int, ttl: int = DAY) -> bool:
    """n번 쓴다. 한도를 넘으면 세지 않고 False"""
    cache.add(key, 0, ttl)
    if cache.incr(key, n) > limit:
        cache.decr(key, n)
        return False
    return True


def take_profiles(request, n: int) -> bool:
    if n == 0:
        return True
    if not request.session.session_key:
        request.session["on"] = 1      # 빈 세션은 쿠키가 나가지 않는다
        request.session.save()
    mine = f"profiles:{request.session.session_key}"
    if not _take(mine, n, PROFILES_PER_SESSION):
        return False
    if not _take("profiles:all", n, PROFILES_TOTAL):
        cache.decr(mine, n)
        return False
    return True


def take_name() -> bool:
    """닉네임 조회. 추천에 쓰는 세션 한도를 깎지 않게 전체 횟수만 따로 센다"""
    return _take("names:all", 1, PROFILES_TOTAL)


def _ip(request) -> str:
    """접속한 사람의 주소. 공개 서버에서는 waitress가 Tailscale이 알려 준 주소로 바꿔 준다 (serve.py)"""
    return request.META.get("REMOTE_ADDR", "")


def take_login(request, username: str) -> bool:
    """비밀번호를 확인하기 전에 센다. 맞으면 forget_login으로 지운다.
    아이디만으로 세면 남이 일부러 틀려 주인을 못 들어오게 할 수 있어서 주소와 함께 센다"""
    ip = _ip(request)
    return (_take(f"login:{ip}", 1, LOGINS_PER_IP, LOGIN_WINDOW)
            and _take(_login_key(ip, username), 1, LOGINS_PER_NAME, LOGIN_WINDOW))


def _login_key(ip: str, username: str) -> str:
    return f"login:{ip}:{hashlib.sha256(username.lower().encode()).hexdigest()}"


def forget_login(request, username: str) -> None:
    cache.delete(_login_key(_ip(request), username))


def take_signup(request) -> bool:
    return _take(f"signup:{_ip(request)}", 1, SIGNUPS_PER_IP)


def take_event(request, session: str) -> bool:
    return _take(f"events:{session}", 1, EVENTS_PER_SESSION) and _take(f"events:ip:{_ip(request)}", 1, EVENTS_PER_IP)


def take_friends(request) -> bool:
    return _take(f"friends:{_ip(request)}", 1, FRIENDS_PER_IP) and _take("friends:all", 1, FRIENDS_TOTAL)


def take_llm() -> bool:
    return _take("llm:all", 1, LLM_TOTAL)
