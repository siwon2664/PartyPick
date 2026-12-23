"""공개용 서버. 개발할 때는 manage.py runserver를 쓴다.

    cd frontend && npm run build && cd ..
    .venv\\Scripts\\python backend\\serve.py <공개 주소의 호스트 이름>

127.0.0.1:8080에서만 듣는다. 밖으로 여는 일은 Tailscale Funnel이 한다 (docs/배포.md).
"""
import os
import sys

if len(sys.argv) != 2:
    sys.exit(__doc__)
os.environ["DJANGO_DEBUG"] = "0"
os.environ["DJANGO_ALLOWED_HOSTS"] = f"{sys.argv[1]},localhost,127.0.0.1"
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402
from waitress import serve  # noqa: E402

from recommend.views import recommender, reranker  # noqa: E402

if __name__ == "__main__":
    if not (settings.DIST / "index.html").exists():
        sys.exit("화면 빌드가 없어요. frontend에서 npm run build를 먼저 실행해 주세요.")
    recommender(), reranker()      # 첫 사용자가 기다리지 않게 미리 읽는다
    print("준비됐어요: http://127.0.0.1:8080", flush=True)
    serve(get_wsgi_application(), host="127.0.0.1", port=8080, threads=8, ident=None,
          max_request_body_size=3_000_000,                 # 기본값은 1GB. 화면이 보내는 가장 큰 것이 100KB다
          # 모든 요청이 Tailscale을 거쳐 127.0.0.1에서 온다. 횟수 제한 (limits.py)에 쓸 접속한 사람의 주소를 받는다
          trusted_proxy="127.0.0.1", trusted_proxy_headers={"x-forwarded-for"})
