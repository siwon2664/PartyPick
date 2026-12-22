"""공개 주소로 열었을 때의 호출 한도. 처음 쓴 때부터 24시간 동안 센다.

ponytail: 횟수를 서버 메모리에 세서 다시 켜면 0이 되고 프로세스 하나에서만 맞다. 여러 프로세스로 늘리면 CACHES를 Redis로 바꾼다.
"""
from django.core.cache import cache

DAY = 86400
PROFILES_PER_SESSION = 50      # README 5.1
PROFILES_TOTAL = 3000          # 쿠키를 지우고 반복하는 경우를 막는다 (스팀 API는 하루 100,000회)
LLM_TOTAL = 500                # README의 피드백 기간 가정(추천 300 + 자연어 검색 150)보다 조금 크게


def _take(key: str, n: int, limit: int) -> bool:
    """n번 쓴다. 한도를 넘으면 세지 않고 False"""
    cache.add(key, 0, DAY)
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


def take_llm() -> bool:
    return _take("llm:all", 1, LLM_TOTAL)
