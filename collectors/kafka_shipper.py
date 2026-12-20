"""수집기가 파일에 쌓은 줄을 Kafka 토픽으로 보낸다 (B 인수인계 3번 "Kafka가 준비되면", 계약 ①).

수집기는 파일에만 쓰고, 이 작업이 파일 끝을 따라가며 새 줄을 보낸다. 파일마다 어디까지 보냈는지를
`data/live/kafka_shipper_state.json`에 남기므로, Kafka가 꺼져 있던 동안의 줄은 다시 켜지면 이어서 보내고
같은 줄을 두 번 보내지 않는다 (보낸 직후 기록 전에 꺼지면 그 묶음만 한 번 더 갈 수 있다 → /clean에서 중복 제거).

| 파일                                        | 토픽           | key (README 3.3)        |
| data/live/stream_viewers/*/dt=*/hour=*.jsonl | stream-viewers | platform:category_id    |
| data/live/player_counts/dt=*/hour=*.jsonl    | player-counts  | app_id                  |
| data/live/prices/dt=*/hour=*.jsonl           | prices         | app_id                  |
| data/live/reviews/dt=*/hour=*.jsonl          | reviews        | app_id                  |
| data/live/chat_counts/dt=*/hour=*.jsonl      | chat-counts    | game_id (12/20)         |
| data/live/new_apps/dt=*/hour=*.jsonl         | new-apps       | app_id (12/20)          |

- 값은 파일의 한 줄 그대로 (`/raw` 한 줄 = Kafka 메시지, 계약 ③). 메시지 시각은 polled_at (채팅 수는 minute)
- 아직 다 쓰지 않은 마지막 줄 (줄바꿈 전)은 다음 바퀴에 보낸다

    python -X utf8 -m collectors.kafka_shipper           # 계속 돈다 (5초마다)
    python -X utf8 -m collectors.kafka_shipper --once    # 밀린 줄을 한 번 보내고 끝낸다
"""

import argparse
import json
import sys
import threading
import time
from datetime import datetime

from collectors.common import LIVE, UTC, load_env, log, safe_error, setup_logging, single_instance

ROUTES = [  # (data/live 아래 폴더, 토픽, key 만들기)
    ("stream_viewers", "stream-viewers", lambda m: f"{m['platform']}:{m['category_id'] or ''}"),
    ("player_counts", "player-counts", lambda m: str(m["app_id"])),
    ("prices", "prices", lambda m: str(m["app_id"])),
    ("reviews", "reviews", lambda m: str(m["app_id"])),
    ("chat_counts", "chat-counts", lambda m: str(m["game_id"] or "")),
    ("new_apps", "new-apps", lambda m: str(m["app_id"])),
]
STATE = "kafka_shipper_state.json"
EVERY_SEC = 5
BATCH_BYTES = 4_000_000  # 한 번에 읽는 양 (밀린 줄이 많을 때 나눠 보낸다)


def event_ms(message):
    """polled_at (채팅 수는 minute) → 밀리초. 없거나 못 읽으면 None (Kafka가 보낸 시각을 쓴다)."""
    try:
        at = datetime.strptime(message.get("polled_at") or message["minute"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        return int(at.timestamp() * 1000)
    except (KeyError, TypeError, ValueError):
        return None


class Shipper:
    def __init__(self, producer, live=None):
        self.producer = producer
        self.live = live or LIVE
        self.state_path = self.live / STATE
        self.offsets = json.loads(self.state_path.read_text("utf-8")) if self.state_path.exists() else {}

    def files(self):
        for folder, topic, key in ROUTES:
            for f in sorted((self.live / folder).rglob("hour=*.jsonl")):
                yield f, topic, key

    def save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.offsets, sort_keys=True), "utf-8")
        tmp.replace(self.state_path)

    def ship_file(self, path, topic, key_of):
        """새로 생긴 완성된 줄을 보낸다. 모두 성공하면 위치를 앞으로. 보낸 줄 수, 건너뛴 줄 수."""
        name = path.relative_to(self.live).as_posix()
        start = self.offsets.get(name, 0)
        with open(path, "rb") as f:
            f.seek(start)
            chunk = f.read(BATCH_BYTES)
        end = chunk.rfind(b"\n")
        if end < 0:
            return 0, 0
        chunk = chunk[:end + 1]
        sends, bad, pos = [], 0, 0  # sends: (future 또는 None, 이 줄이 끝나는 위치)
        for raw in chunk.splitlines(keepends=True):
            pos += len(raw)
            line = raw.rstrip(b"\r\n")
            if not line.strip():
                sends.append((None, pos))
                continue
            try:
                message = json.loads(line)
                key = key_of(message).encode("utf-8")
            except (ValueError, KeyError, TypeError):
                bad += 1  # 깨진 줄은 원본 파일에 남기고 보내지 않는다
                sends.append((None, pos))
                continue
            sends.append((self.producer.send(topic, value=line, key=key, timestamp_ms=event_ms(message)), pos))

        # 앞에서부터 차례로 성공한 줄까지만 위치를 옮긴다. 중간에 실패하면 그 뒤만 다음에 다시 보낸다
        error, done = None, 0
        try:
            self.producer.flush(timeout=60)
        except Exception as e:
            error = e
        for fut, end_at in sends:
            if fut is not None:
                try:
                    fut.get(timeout=1 if error else 60)
                except Exception as e:
                    error = error or e
                    break
            done = end_at
        if done:
            self.offsets[name] = start + done
            self.save()
        if error:
            raise error
        return sum(f is not None for f, _ in sends), bad

    def ship_all(self):
        sent = bad = 0
        for path, topic, key_of in self.files():
            while True:
                n, b = self.ship_file(path, topic, key_of)
                sent, bad = sent + n, bad + b
                if n + b == 0:
                    break
        return sent, bad


def make_producer(servers):
    from kafka import KafkaProducer
    return KafkaProducer(bootstrap_servers=servers.split(","), acks="all", linger_ms=50, retries=5,
                         max_in_flight_requests_per_connection=1, compression_type="gzip",
                         client_id="partypick-shipper")


def run(servers, once, stop):
    shipper, wait = None, EVERY_SEC
    while not stop.is_set():
        try:
            if shipper is None:
                shipper = Shipper(make_producer(servers))
                log.info("Kafka 연결 (%s)", servers)
            sent, bad = shipper.ship_all()
            if sent or bad:
                log.info("보냄 %d줄%s", sent, f", 깨진 줄 {bad}개 건너뜀" if bad else "")
            wait = EVERY_SEC
        except Exception as e:  # Kafka가 꺼져 있으면 기다렸다 다시 (최대 1분)
            log.warning("Kafka 보내기 실패: %s. %d초 뒤 다시", safe_error(e), wait)
            if shipper is not None:
                try:
                    shipper.producer.close(timeout=5)
                except Exception:
                    pass
            shipper, wait = None, min(wait * 2, 60)
            if once:
                return 1
        if once:
            return 0
        stop.wait(wait)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args(argv)
    setup_logging("kafka_shipper")
    servers = load_env().get("KAFKA_BOOTSTRAP_SERVERS") or "127.0.0.1:9092"
    lock = single_instance("kafka_shipper")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    stop = threading.Event()
    try:
        return run(servers, args.once, stop)
    except KeyboardInterrupt:
        stop.set()
        log.info("멈춤")
        return 0


if __name__ == "__main__":
    sys.exit(main())
