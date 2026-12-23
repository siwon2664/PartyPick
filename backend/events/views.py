"""POST /api/v1/events  {"type": "final_pick" | "final_pick_cancel", "run_id": "추천 결과 하나의 UUID", "app_id": 730}

"이 게임으로 할게요"와 그 취소. session_id는 서버 세션에서 만든다 (화면이 보내지 않음).
다른 게임으로 바꿀 때 화면은 앞 게임 취소 → 새 게임 선택 순서로 보낸다 (README 3.3).
"""
import json
import re
import uuid

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from recommend import limits

from . import kafka
from .models import UserEvent

TYPES = {"final_pick", "final_pick_cancel"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def bad(msg, status=400):
    return JsonResponse({"error": {"code": "INVALID_EVENT", "message": msg}}, status=status)


def session_id(request):
    sid = request.session.get("sid")
    if not sid:
        sid = request.session["sid"] = str(uuid.uuid4())
    return sid


@require_POST
def events(request):
    try:
        b = json.loads(request.body or b"{}")
        kind, run_id, app_id = b["type"], str(b["run_id"]).lower(), int(b["app_id"])
        assert kind in TYPES and UUID.fullmatch(run_id) and app_id > 0
    except (ValueError, KeyError, TypeError, AssertionError):
        return bad("type은 final_pick 또는 final_pick_cancel, run_id는 UUID, app_id는 숫자예요")
    sid = session_id(request)
    if not limits.take_event(request, sid):
        return bad("오늘 고를 수 있는 횟수를 넘었어요", 429)
    e = UserEvent.objects.create(session_id=sid, type=kind, run_id=run_id, app_id=app_id,
                                 created_at=timezone.now().replace(microsecond=0),
                                 user=request.user if request.user.is_authenticated else None)
    e.sent = kafka.send(e.message())
    if e.sent:
        e.save(update_fields=["sent"])
    return JsonResponse({"event_id": str(e.event_id), "sent": e.sent}, status=201)
