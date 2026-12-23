"""Django에 없는 보안 헤더. CSP는 Django 것을 쓴다 (settings.SECURE_CSP)."""
import logging

from django.http import JsonResponse

log = logging.getLogger(__name__)


def security_headers(get_response):
    def middleware(request):
        r = get_response(request)
        r["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        # https는 Tailscale이 받고 여기에는 http로 넘어와서 Django의 SECURE_HSTS_SECONDS는 헤더를 보내지 않는다.
        # http로 받은 것 (127.0.0.1)은 브라우저가 무시한다
        r["Strict-Transport-Security"] = "max-age=31536000"
        return r
    return middleware


def refuse_odd_input(get_response):
    """괄호를 수만 번 겹친 JSON이나 너무 큰 숫자는 500 대신 400으로 거절한다. API마다 따로 막지 않게 여기서 한 번에 한다."""
    def middleware(request):
        return get_response(request)

    def process_exception(request, e):
        if request.path.startswith("/api/") and isinstance(e, (RecursionError, OverflowError)):
            log.warning("이상한 입력 거절: %s %s", request.path, type(e).__name__, exc_info=e)
            return JsonResponse({"error": {"code": "INVALID_INPUT", "message": "요청 형식을 확인해 주세요"}}, status=400)

    middleware.process_exception = process_exception
    return middleware
