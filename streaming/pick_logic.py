"""파티픽에서 많이 고르는 게임 (Flink 흐름 `picks`의 순수 논리). README 4.3 계보: user-events의 final_pick − final_pick_cancel,
최근 7일 → game-stats.final_picks_7d.

- 선택 하나 = 같은 세션의 같은 추천 실행 (session_id, run_id)에서 이 게임을 고른 것. 게임마다 {선택 키: [시각 ms, 골랐나]}
- 같은 선택 키에 이벤트가 또 오면 더 늦은 것이 이긴다 (선택 → 취소 → 다시 선택도 된다). 같은 이벤트가 다시 와도 결과가 같다
- 최근 7일 = 한국 날짜로 오늘 포함 7일 (시간대 계약). 한국 자정에 하루씩 밀린다
- 고른 사람이 없으면 0 (모름이 아니라 0). 이벤트가 한 번도 없던 게임은 문서를 내지 않는다
"""

import json
from datetime import datetime, timezone

WINDOW_DAYS = 7
DAY_MS = 86_400_000
KST_MS = 9 * 3_600_000
TYPES = {"final_pick": True, "final_pick_cancel": False}


def to_ms(iso):
    """UTC ISO 문자열 → epoch ms. Z, +00:00, 소수점 초를 받는다."""
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return int(t.timestamp() * 1000)


def kst_day(ms):
    return (ms + KST_MS) // DAY_MS


def next_kst_midnight(ms):
    return (kst_day(ms) + 1) * DAY_MS - KST_MS


def first_day(now_ms):
    """최근 7일의 첫 한국 날짜."""
    return kst_day(now_ms) - (WINDOW_DAYS - 1)


def apply(picks, msg, now_ms):
    """picks에 이벤트 하나를 반영한다. 최종 선택·취소가 아니거나, 7일 밖이거나, 더 늦은 이벤트가 이미 있으면 False."""
    picked = TYPES.get(msg.get("type"))
    if picked is None or not msg.get("session_id"):
        return False
    ms = to_ms(msg["created_at"])
    if kst_day(ms) < first_day(now_ms):
        return False
    key = f"{msg['session_id']}|{msg.get('run_id') or ''}"
    cur = picks.get(key)
    if cur is not None and cur[0] > ms:
        return False
    picks[key] = [ms, picked]
    return cur is None or cur[1] != picked


def prune(picks, now_ms):
    start = first_day(now_ms)
    for k in [k for k, (ms, _) in picks.items() if kst_day(ms) < start]:
        del picks[k]
    return picks


def count(picks, now_ms):
    start = first_day(now_ms)
    return sum(1 for ms, picked in picks.values() if picked and kst_day(ms) >= start)


def make_doc(app_id, picks, now_ms):
    at = datetime.fromtimestamp(now_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"app_id": int(app_id), "final_picks_7d": count(picks, now_ms), "picks_updated_at": at}


def to_json(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
