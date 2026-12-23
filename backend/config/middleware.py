"""Django에 없는 보안 헤더. CSP는 Django 것을 쓴다 (settings.SECURE_CSP)."""


def security_headers(get_response):
    def middleware(request):
        r = get_response(request)
        r["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        # https는 Tailscale이 받고 여기에는 http로 넘어와서 Django의 SECURE_HSTS_SECONDS는 헤더를 보내지 않는다.
        # http로 받은 것 (127.0.0.1)은 브라우저가 무시한다
        r["Strict-Transport-Security"] = "max-age=31536000"
        return r
    return middleware
