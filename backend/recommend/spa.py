"""빌드한 Vue 화면(frontend/dist)을 API와 같은 주소에서 내보낸다."""
from django.conf import settings
from django.http import Http404
from django.views.decorators.http import require_safe
from django.views.static import serve


@require_safe
def spa(request, path=""):
    if path.startswith(("api/", "admin/")):
        raise Http404
    try:
        if path.startswith("assets/"):             # 파일 이름에 해시가 있어 오래 저장해도 된다
            r = serve(request, path, settings.DIST)
            r["Cache-Control"] = "public, max-age=31536000, immutable"
            return r
        return serve(request, path, settings.DIST)
    except Http404:
        if path.startswith("assets/"):
            raise
    r = serve(request, "index.html", settings.DIST)  # /party 같은 화면 주소는 vue-router가 처리한다
    r["Cache-Control"] = "no-cache"
    return r
