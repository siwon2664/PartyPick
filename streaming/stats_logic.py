"""game-stats 계산 규칙. Flink 없이도 돌아가게 순수 파이썬으로 둔다 (시험은 streaming/tests).

흐름 (README 3.4, 4.9)
1. 방송 한 바퀴 모으기 (`Snapshot`, 플랫폼마다): 같은 `polled_at`의 줄을 모은다. Kafka는 같은 줄을 두 번 줄 수
   있어서 (`platform`, `stream_id`, `polled_at`)이 같으면 한 번만 센다. 다 모이면 매핑 표로 `app_id`를 붙여 게임마다
   시청자를 더한다. 지난 3일 안에 보인 게임이 이번 바퀴에 없으면 0을 보낸다 (평소 값에 0도 들어가야 해서)
2. 게임마다 (`GameState`): 플랫폼별 시청자, 스팀 동접의 최신 값과 평소 값 (최근 3일 평균, 3일이 차기 전에는
   최근 1시간 평균)을 들고 있다가 문서를 만든다
"""

import json
from datetime import datetime, timezone

PLATFORMS = ("twitch", "chzzk", "soop")
METRICS = PLATFORMS + ("players",)
HOUR = 3600
DAY = 86400
BASE_3D = 3 * DAY
BASE_1H = HOUR
KNOWN_FOR = 3 * DAY              # 이 기간 안에 보인 게임은 방송이 없으면 0을 보냄
MIN_BASE_VIEWERS = 20            # 🔸 평소 시청자가 이보다 적은 플랫폼은 viewer_ratio 평균에서 뺌 (작은 수의 배율이 튀어서)
HOT_VIEWER, HOT_PLAYER = 1.5, 1.2


def parse_ts(text):
    """'2026-12-19T11:00:00Z' → epoch 초 (int)."""
    return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


def iso(sec):
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- 1. 방송 한 바퀴 ----------

class Snapshot:
    """한 플랫폼의 한 `polled_at` 방송 목록. streams: stream_id → (category_id, viewers)."""

    def __init__(self, polled_at):
        self.polled_at = polled_at
        self.streams = {}

    def add(self, msg):
        """새 방송이면 True, 같은 방송이 또 오면 False (Kafka 중복)."""
        sid = msg.get("stream_id")
        if sid is None or sid in self.streams:
            return False
        self.streams[sid] = (msg.get("category_id"), msg.get("viewer_count"))
        return True

    def per_app(self, platform, cmap):
        """매핑 표로 게임마다 시청자를 더한다. 스팀 게임 (is_game, app_id 있음)만. 시청자 수를 모르면 0으로 보지 않고 뺀다."""
        out = {}
        for cid, viewers in self.streams.values():
            app = cmap.get((platform, cid))
            if app is None or viewers is None:
                continue
            out[app] = out.get(app, 0) + int(viewers)
        return out


def snapshot_events(platform, polled_at, per_app, known):
    """게임마다 보낼 (app_id, platform, polled_at, viewers). known (app_id → 마지막으로 본 시각)도 고친다.

    이번에 없는 게임은 0, 3일 넘게 안 보인 게임은 잊는다."""
    events = []
    for app, v in per_app.items():
        known[app] = polled_at
        events.append((app, platform, polled_at, v))
    for app in list(known):
        if app in per_app:
            continue
        if polled_at - known[app] > KNOWN_FOR:
            del known[app]
        elif known[app] < polled_at:
            events.append((app, platform, polled_at, 0))
    return events


# ---------- 2. 게임마다 ----------

def new_state():
    """now: metric → (polled_at, value), hours: metric → {hour: [sum, count]}, recent: metric → [(polled_at, value)]."""
    return {"now": {}, "hours": {m: {} for m in METRICS}, "recent": {m: [] for m in METRICS}, "seen": {m: [] for m in METRICS}}


def add_sample(state, metric, polled_at, value):
    """값 하나를 넣는다. 같은 시각 값이 또 오면 (재처리, 중복) 무시한다. 늦게 온 옛 값은 평소 값에만 넣는다."""
    if value is None:
        return False
    seen = state["seen"][metric]
    if polled_at in seen:
        return False
    seen.append(polled_at)
    seen.sort()
    del seen[:-400]                       # 같은 값이 두 번 오는 것은 몇 분 안이라 최근 것만 기억
    cur = state["now"].get(metric)
    if cur is None or polled_at >= cur[0]:
        state["now"][metric] = (polled_at, value)
    h = state["hours"][metric].setdefault(polled_at // HOUR * HOUR, [0, 0])
    h[0] += value
    h[1] += 1
    recent = state["recent"][metric]
    recent.append((polled_at, value))
    newest = max(p for p, _ in recent)
    state["recent"][metric] = [(p, v) for p, v in recent if p > newest - BASE_1H - 600]
    oldest_hour = newest - BASE_3D - HOUR
    for hour in [hr for hr in state["hours"][metric] if hr < oldest_hour]:
        del state["hours"][metric][hour]
    return True


def baseline(state, metric, at, mode):
    """`at` 전 (at은 빼고) 평소 평균. mode '3d'면 최근 3일, '1h'면 최근 1시간. 값이 없으면 None."""
    if mode == "1h":
        vals = [v for p, v in state["recent"][metric] if at - BASE_1H <= p < at]
        return sum(vals) / len(vals) if vals else None
    total = count = 0
    cur = state["now"].get(metric)
    for hour, (s, c) in state["hours"][metric].items():
        if at - BASE_3D <= hour + HOUR and hour <= at:
            total += s
            count += c
    if cur is not None and cur[0] == at and count:   # 지금 값은 평소에서 뺀다
        total -= cur[1]
        count -= 1
    return total / count if count else None


def ratio(now, base):
    if now is None or base is None or base <= 0:
        return None
    return round(now / base, 3)


def baseline_mode(at, started_at):
    """수집을 시작하고 3일이 지났으면 '3d', 아니면 '1h' (README 3.4, 6.5 12/19 결정)."""
    return "3d" if at - started_at >= BASE_3D else "1h"


def status_of(viewer_ratio, player_ratio):
    if viewer_ratio is not None and viewer_ratio >= HOT_VIEWER:
        return "hot" if player_ratio is not None and player_ratio >= HOT_PLAYER else "stream"
    return "calm"


def make_doc(app_id, state, started_at, computed_at=None):
    """`game-stats` 메시지 (README 3.4 계약 ①②). 모르는 값은 null.

    더한 항목 (계약에 항목 추가): viewers_now (세 플랫폼 합), viewer_ratios (플랫폼별 배율), baseline ('3d'/'1h'),
    players_at (동접을 잰 시각). updated_at은 이 문서에 쓰인 가장 늦은 수집 시각이다."""
    now = state["now"]
    at = max(p for p, _ in now.values())
    mode = baseline_mode(at, started_at)
    viewers, ratios, used = {}, {}, []
    for p in PLATFORMS:
        cur = now.get(p)
        viewers[p] = cur[1] if cur else None
        base = baseline(state, p, cur[0], mode) if cur else None
        ratios[p] = ratio(viewers[p], base)
        if ratios[p] is not None and base >= MIN_BASE_VIEWERS:
            used.append(ratios[p])
    viewer_ratio = round(sum(used) / len(used), 3) if used else None
    pc = now.get("players")
    players_now = pc[1] if pc else None
    player_ratio = ratio(players_now, baseline(state, "players", pc[0], mode)) if pc else None
    known = [v for v in viewers.values() if v is not None]
    return {
        "app_id": app_id,
        "viewers": viewers,
        "viewers_now": sum(known) if known else None,
        "viewer_ratio": viewer_ratio,
        "viewer_ratios": ratios,
        "players_now": players_now,
        "player_ratio": player_ratio,
        "players_at": iso(pc[0]) if pc else None,
        "chat_per_min": None,            # Flink 흐름 chat이 따로 채움 (계약 ①: 모르는 값도 null로 넣음)
        "status": status_of(viewer_ratio, player_ratio),
        "recent_positive_ratio": None,   # 리뷰 수집기가 생기면 채움
        "final_picks_7d": None,          # user-events가 생기면 채움
        "baseline": mode,
        "updated_at": iso(at),
    }


def mark_surge(state, doc):
    """급상승 = 상태가 hot이 아니었다가 hot이 됨 (README 3.4 알림 surge 🔸). doc에 surge_started를 넣고 상태에 기억한다.

    처음 내는 문서 (지난 상태를 모름)는 알리지 않는다."""
    prev = state.get("last_status")
    doc["surge_started"] = prev is not None and prev != "hot" and doc["status"] == "hot"
    state["last_status"] = doc["status"]
    return doc


LIVE_FIELDS = ("platform", "stream_id", "category_id", "category_name", "title", "viewer_count", "language",
               "started_at", "polled_at", "channel_id", "channel_name", "thumbnail_url", "adult")  # 뒤 넷은 12/20 더함


def live_doc(msg, cmap):
    """stream-viewers 한 줄 → live-streams 문서 (+ app_id). 스팀 게임에 이어지지 않은 방송은 None."""
    app = cmap.get((msg.get("platform"), msg.get("category_id")))
    if app is None or not msg.get("stream_id"):
        return None
    doc = {k: msg.get(k) for k in LIVE_FIELDS}
    doc["app_id"] = app
    return doc


def to_json(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
