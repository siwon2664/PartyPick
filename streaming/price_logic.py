"""가격 반영과 할인 시작 감지 규칙 (README 3.4 알림, 3.6 games 가격 필드). Flink 없이 시험한다."""

import json


def step(last, msg):
    """last: 이 게임의 지난 값 {polled_at, final, discount_pct} 또는 None, msg: `prices` 한 줄.

    → (새 last, 내보낼 문서 또는 None). 같은 시각이나 옛 줄 (Kafka 중복, 늦은 줄)은 무시한다.
    할인 시작 = 지난번 할인이 0이었는데 이번에 0보다 큼. 지난 값을 모르면 (처음 본 게임, null) 알리지 않는다."""
    at = msg.get("polled_at")
    if not at or msg.get("app_id") is None:
        return last, None
    if last is not None and at <= last["polled_at"]:
        return last, None
    pct = msg.get("discount_pct")
    prev = last.get("discount_pct") if last else None
    started = prev is not None and prev == 0 and pct is not None and pct > 0
    doc = {"app_id": int(msg["app_id"]), "price_krw": msg.get("final"), "initial_krw": msg.get("initial"),
           "discount_pct": pct, "discount_end_at": msg.get("discount_end_at"), "price_updated_at": at,
           "sale_started": started, "prev_discount_pct": prev}
    return {"polled_at": at, "final": msg.get("final"), "discount_pct": pct}, doc


def to_json(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
