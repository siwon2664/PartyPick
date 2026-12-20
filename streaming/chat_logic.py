"""게임마다 분당 채팅 수 (Flink 흐름 `chat`의 순수 논리). README 3.4: chat-counts → game-stats.chat_per_min.

- 한 게임의 1분 = 그 1분에 센 Twitch 채널들의 메시지 수 합. 같은 채널·같은 1분이 다시 와도 (Kafka 중복) 한 번만 센다
- 수집기가 1분이 끝나면 그 1분의 채널을 한꺼번에 내므로, 첫 줄이 오고 조금 뒤에 닫는다
- 지켜보는 채널이 없어진 게임은 null (모름. 0은 "채널은 있는데 아무도 안 씀")
"""

import json
from datetime import datetime, timezone

KEEP = 3   # 들고 있는 1분 칸 수 (늦게 온 줄을 위해)


def parse_ts(text):
    return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def iso(sec):
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def add(minutes, minute, channel, count, closed_upto):
    """minutes {1분 시작: {채널: 수}}에 한 줄. 이미 낸 1분이거나 같은 채널이 또 오면 False."""
    if minute <= closed_upto or count is None:
        return False
    chans = minutes.setdefault(minute, {})
    if channel in chans:
        return False
    chans[channel] = int(count)
    for m in sorted(minutes)[:-KEEP]:
        del minutes[m]
    return True


def make_doc(app_id, minute, chans):
    return {"app_id": int(app_id), "chat_per_min": sum(chans.values()) if chans else None,
            "chat_channels": len(chans), "chat_minute": iso(minute)}


def gone_doc(app_id, last_minute):
    """지켜보던 채널이 모두 빠짐 → 모름."""
    return {"app_id": int(app_id), "chat_per_min": None, "chat_channels": 0, "chat_minute": iso(last_minute)}


def to_json(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
