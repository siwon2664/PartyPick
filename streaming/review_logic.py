"""최근 평판 계산 (Flink 흐름 `reviews`의 순수 논리). README 4.4: 최근 30일 긍정 비율 → game-stats.recent_positive_ratio.

- 날짜 칸: 리뷰를 쓴 UTC 날짜 (epoch 일)마다 [긍정 수, 전체 수]
- 최근 30일 = 오늘 포함 30칸. 30일보다 오래된 칸은 지운다
- 리뷰가 MIN_REVIEWS개보다 적으면 비율은 null (모름. 화면은 전체 긍정 비율을 대신 보여 준다)
"""

import json
from datetime import datetime, timezone

WINDOW_DAYS = 30
MIN_REVIEWS = 10   # 🔸 너무 적으면 비율이 크게 흔들림


def day_of(iso):
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() // 86400)


def today(now):
    return int(now.timestamp() // 86400)


def add(days, msg, now_day):
    """days {epoch 일: [긍정, 전체]}에 리뷰 하나를 더한다. 30일 밖이거나 추천 여부를 모르면 False."""
    if msg.get("voted_up") is None:
        return False
    d = day_of(msg["timestamp_created"])
    if d <= now_day - WINDOW_DAYS or d > now_day + 1:
        return False
    pos, total = days.get(d, [0, 0])
    days[d] = [pos + (1 if msg["voted_up"] else 0), total + 1]
    return True


def prune(days, now_day):
    for d in [d for d in days if d <= now_day - WINDOW_DAYS]:
        del days[d]
    return days


def summary(days, now_day):
    """(최근 30일 긍정 비율 또는 None, 리뷰 수)."""
    pos = total = 0
    for d, (p, t) in days.items():
        if d > now_day - WINDOW_DAYS:
            pos, total = pos + p, total + t
    return (round(pos / total, 4) if total >= MIN_REVIEWS else None), total


def make_doc(app_id, days, now):
    ratio, total = summary(days, today(now))
    return {"app_id": int(app_id), "recent_positive_ratio": ratio, "recent_reviews_30d": total,
            "reviews_updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def to_json(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
