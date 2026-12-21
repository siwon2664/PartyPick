"""user-events 보내기. Kafka가 꺼져 있어도 화면은 정상이어야 해서 짧게 기다리고 실패는 로그에만 (종류만) 남긴다.

토픽은 USER_EVENTS_TOPIC (기본 user-events). 시험할 때는 user-events-test로 바꿔 실제 선택 기록 (평가 정답)을 더럽히지 않는다.
"""
import json
import logging
import os
import threading

log = logging.getLogger(__name__)
_lock = threading.Lock()
_producer = None


def topic():
    return os.environ.get("USER_EVENTS_TOPIC", "user-events")


def _get():
    global _producer
    with _lock:
        if _producer is None:
            from kafka import KafkaProducer
            _producer = KafkaProducer(
                bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092").split(","),
                key_serializer=str.encode, value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode(),
                acks=1, max_block_ms=3000, request_timeout_ms=5000, retries=2)
        return _producer


def send(msg: dict) -> bool:
    """key = session_id (계약). 받았다는 답을 3초까지 기다린다."""
    try:
        _get().send(topic(), key=msg["session_id"], value=msg).get(timeout=3)
        return True
    except Exception as e:      # noqa: BLE001 - 어떤 실패든 화면은 계속
        log.warning("user-events 보내기 실패: %s", type(e).__name__)
        return False
