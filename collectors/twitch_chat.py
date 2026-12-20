"""Twitch 채팅 수 수집기 (README 3.3 `chat-counts`, 3.2 "Twitch 채팅 IRC, 상시").

Twitch 공식 채팅 (IRC, irc.chat.twitch.tv:6697 TLS)에 이름 없이 (justinfan, 읽기 전용) 들어가 채널마다 1분에
메시지가 몇 개 왔는지만 센다. 메시지 내용과 보낸 사람은 저장하지 않는다.

- 채널: 방송 수집기 (stream_viewers)의 최근 Twitch 바퀴에서 스팀 게임에 이어진 방송을 시청자 많은 순으로 200개.
  한 게임이 다 차지하지 않게 게임마다 5개까지 🔸. 5분마다 다시 골라 새 채널에 들어가고 빠진 채널에서 나온다
- 들어가기는 Twitch 한도 (10초에 20번) 안에서 0.6초에 하나씩
- 1분이 끝나면 그 1분 내내 들어가 있던 채널만 한 줄씩 낸다 (메시지가 없으면 0). 중간에 들어왔거나 연결이 끊긴
  채널은 그 1분을 내지 않는다 (모르는 값과 0을 구분)
- 줄: `channel, game_id, minute, message_count` (계약 ①). `game_id`는 Twitch 카테고리 번호 (문자열), `minute`은 그 1분의
  시작 (UTC). 파일은 data/live/chat_counts/dt=/hour=.jsonl (minute의 한국 시각), Kafka 보내기는 kafka_shipper가 한다
- 수집 기록: 1분마다 collection_log에 source `chat_counts`, polled_at = minute

    python -X utf8 -m collectors.twitch_chat
"""

import json
import random
import socket
import ssl
import sys
import time
from datetime import datetime

from collectors.common import (LIVE, ROOT, UTC, append_jsonl, iso_utc, log, partition_path, safe_error, setup_logging,
                               single_instance, write_collection_log)

HOST, PORT = "irc.chat.twitch.tv", 6697
SOURCE = "chat_counts"
CHANNELS, PER_GAME = 200, 5
JOIN_GAP = 0.6            # Twitch: 10초에 JOIN 20번까지
REFRESH_SEC, REFRESH_OFFSET = 300, 150   # 5분마다, 방송 수집 (매 5분 0초 시작) 끝난 뒤
FLUSH_DELAY = 2           # 1분이 끝나고 이만큼 뒤에 낸다
SILENT_SEC = 360          # Twitch는 5분쯤마다 PING을 보낸다. 이보다 조용하면 끊긴 것으로 본다
CMAP = ROOT / "data" / "clean" / "category_map" / "category_map.parquet"


# ---------- 채널 고르기 ----------

def latest_twitch_rows(live=LIVE):
    """방송 수집기의 가장 최근 Twitch 바퀴 (같은 polled_at)의 줄들."""
    files = sorted((live / "stream_viewers" / "twitch").glob("dt=*/hour=*.jsonl"))[-2:]
    rows = []
    for f in files:
        for line in f.read_text("utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    if not rows:
        return []
    last = max(r.get("polled_at") or "" for r in rows)
    return [r for r in rows if r.get("polled_at") == last]


READ_CMAP = """
import json, sys
import pandas as pd
d = pd.read_parquet(sys.argv[1], columns=["platform", "category_id", "is_game", "app_id"])
d = d[(d.platform == "twitch") & d.is_game.fillna(False).astype(bool) & d.app_id.notna()]
print(json.dumps(sorted(set(d.category_id.astype(str)))))
"""
_cmap = {"mtime": None, "games": set()}


def steam_categories(path=CMAP):
    """매핑 표에서 스팀 게임에 이어진 Twitch 카테고리 번호들. 파일이 바뀌었을 때만 따로 띄운 파이썬에서 읽는다
    (pandas를 이 수집기에 올려 두면 메모리를 100MB쯤 더 씀)."""
    import subprocess
    mtime = path.stat().st_mtime
    if mtime != _cmap["mtime"]:
        out = subprocess.run([sys.executable, "-X", "utf8", "-c", READ_CMAP, str(path)], capture_output=True,
                             timeout=120, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _cmap.update(mtime=mtime, games=set(json.loads(out.stdout)))
    return _cmap["games"]


def pick_channels(rows, games, limit=CHANNELS, per_game=PER_GAME):
    """rows 가운데 스팀 게임 방송을 시청자 많은 순으로, 게임마다 per_game개까지 limit개. {채널 로그인: 카테고리 번호}."""
    out, per = {}, {}
    for r in sorted(rows, key=lambda r: -(r.get("viewer_count") or 0)):
        ch, cat = (r.get("channel_id") or "").lower(), r.get("category_id")
        if not ch or cat not in games or ch in out or per.get(cat, 0) >= per_game:
            continue
        out[ch] = cat
        per[cat] = per.get(cat, 0) + 1
        if len(out) >= limit:
            break
    return out


# ---------- IRC 줄 읽기 ----------

def parse(line):
    """IRC 한 줄 → (명령, 채널 또는 None, 보낸 쪽 이름 또는 None). 태그 (@...)는 건너뛴다."""
    if line.startswith("@"):
        line = line.split(" ", 1)[1] if " " in line else ""
    prefix = None
    if line.startswith(":"):
        prefix, _, line = line[1:].partition(" ")
    parts = line.split(" ")
    cmd = parts[0].upper() if parts else ""
    chan = parts[1][1:].lower() if len(parts) > 1 and parts[1].startswith("#") else None
    nick = prefix.split("!", 1)[0].lower() if prefix else None
    return cmd, chan, nick


# ---------- 1분 세기 ----------

def minute_of(ts):
    return int(ts // 60 * 60)


class Counts:
    """채널마다 1분 메시지 수. joined: 채널 → 들어간 시각. 연결이 끊기면 모두 비운다."""

    def __init__(self):
        self.joined, self.counts, self.conn_since = {}, {}, None

    def connected(self, ts):
        self.joined, self.conn_since = {}, ts

    def disconnected(self):
        self.joined, self.conn_since = {}, None

    def join(self, ch, ts):
        self.joined.setdefault(ch, ts)

    def part(self, ch):
        self.joined.pop(ch, None)

    def message(self, ch, ts):
        if ch in self.joined:
            key = (minute_of(ts), ch)
            self.counts[key] = self.counts.get(key, 0) + 1

    def flush(self, minute, channels):
        """minute 시작 1분의 줄들. 그 1분 내내 들어가 있던 채널만 (channels: 채널 → 지금 카테고리)."""
        rows = []
        if self.conn_since is not None and self.conn_since <= minute:
            stamp = iso_utc(datetime.fromtimestamp(minute, UTC))
            for ch, at in sorted(self.joined.items()):
                if at <= minute and ch in channels:
                    rows.append({"channel": ch, "game_id": channels[ch], "minute": stamp,
                                 "message_count": self.counts.get((minute, ch), 0)})
        for key in [k for k in self.counts if k[0] <= minute]:
            del self.counts[key]
        return rows


# ---------- 연결 ----------

class Irc:
    def __init__(self):
        self.sock, self.buf = None, b""
        self.nick = f"justinfan{random.randint(10000, 99999)}"

    def connect(self):
        raw = socket.create_connection((HOST, PORT), timeout=20)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
        self.sock.settimeout(0.5)
        self.buf = b""
        self.send(f"NICK {self.nick}")

    def send(self, text):
        self.sock.sendall((text + "\r\n").encode("utf-8"))

    def lines(self):
        """받은 줄들 (0.5초 기다림). 연결이 닫히면 ConnectionError."""
        try:
            data = self.sock.recv(65536)
        except (socket.timeout, ssl.SSLWantReadError):
            return []
        if not data:
            raise ConnectionError("closed")
        self.buf += data
        *done, self.buf = self.buf.split(b"\r\n")
        return [d.decode("utf-8", "replace") for d in done if d]

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None


class Collector:
    def __init__(self, irc=None, live=LIVE):
        self.irc, self.live, self.counts = irc or Irc(), live, Counts()
        self.channels = {}            # 들어가 있어야 할 채널 → 카테고리
        self.to_join, self.join_at = [], 0.0
        self.next_flush = minute_of(time.time()) + 60 + FLUSH_DELAY
        self.next_refresh = 0.0
        self.heard_at = 0.0
        self.per_min = []             # 10분 요약 로그용

    def refresh(self):
        try:
            want = pick_channels(latest_twitch_rows(self.live), steam_categories())
        except Exception as e:  # 파일이나 매핑을 못 읽으면 지금 채널을 그대로 둔다
            log.warning("채널 고르기 실패: %s", safe_error(e))
            return
        if not want:
            return
        gone = [ch for ch in self.channels if ch not in want]
        for ch in gone:
            self.irc.send(f"PART #{ch}")
            self.counts.part(ch)
        new = [ch for ch in want if ch not in self.channels]
        self.channels = want
        self.to_join = [ch for ch in self.to_join if ch in want] + [ch for ch in new if ch not in self.to_join]
        log.info("채널 %d개 (새로 %d, 나옴 %d)", len(want), len(new), len(gone))

    def on_line(self, line, now):
        self.heard_at = now
        cmd, chan, nick = parse(line)
        if cmd == "PING":
            self.irc.send("PONG" + line[4:])
        elif cmd == "PRIVMSG" and chan:
            self.counts.message(chan, now)
        elif cmd == "JOIN" and chan and nick == self.irc.nick:
            self.counts.join(chan, now)
        elif cmd == "PART" and chan and nick == self.irc.nick:
            self.counts.part(chan)
        elif cmd == "RECONNECT":
            raise ConnectionError("reconnect")

    def flush(self, minute):
        rows = self.counts.flush(minute, self.channels)
        at = datetime.fromtimestamp(minute, UTC)
        append_jsonl(partition_path(SOURCE, at), rows)
        write_collection_log(SOURCE, at, "ok" if rows else "fail", len(rows))
        self.per_min.append((len(rows), sum(r["message_count"] for r in rows)))
        if len(self.per_min) >= 10:
            log.info("최근 10분: 채널 평균 %.0f개, 1분 메시지 평균 %.0f개", sum(c for c, _ in self.per_min) / 10,
                     sum(m for _, m in self.per_min) / 10)
            self.per_min = []

    def tick(self, now):
        """시각에 맞춰 할 일: 1분 내기, 채널 다시 고르기, 하나씩 들어가기."""
        while now >= self.next_flush:
            self.flush(self.next_flush - FLUSH_DELAY - 60)
            self.next_flush += 60
        if now >= self.next_refresh:
            self.refresh()
            self.next_refresh = (now - REFRESH_OFFSET) // REFRESH_SEC * REFRESH_SEC + REFRESH_SEC + REFRESH_OFFSET
        if self.to_join and now >= self.join_at:
            self.irc.send(f"JOIN #{self.to_join.pop(0)}")
            self.join_at = now + JOIN_GAP

    def session(self):
        """한 번 연결해서 끊길 때까지."""
        self.irc.connect()
        now = time.time()
        self.counts.connected(now)
        self.heard_at = now
        self.to_join = list(self.channels)
        log.info("연결됨, 들어갈 채널 %d개", len(self.to_join))
        while True:
            for line in self.irc.lines():
                self.on_line(line, time.time())
            now = time.time()
            if now - self.heard_at > SILENT_SEC:
                raise ConnectionError("silent")
            self.tick(now)

    def run(self):
        wait = 2
        while True:
            started = time.time()
            try:
                self.session()
            except Exception as e:  # 끊기면 다시 붙는다 (2초부터 최대 60초)
                log.warning("연결 끊김: %s", safe_error(e))
            finally:
                self.irc.close()
                self.counts.disconnected()
            wait = 2 if time.time() - started > 300 else min(wait * 2, 60)
            end = time.time() + wait
            while time.time() < end:      # 기다리는 동안에도 1분 줄 (없음)과 수집 기록은 낸다
                self.tick_offline(time.time())
                time.sleep(0.5)

    def tick_offline(self, now):
        while now >= self.next_flush:
            self.flush(self.next_flush - FLUSH_DELAY - 60)
            self.next_flush += 60


def main():
    setup_logging("twitch_chat")
    lock = single_instance("twitch_chat")
    if lock is None:
        log.info("이미 켜져 있어 끝낸다")
        return 0
    try:
        Collector().run()
    except KeyboardInterrupt:
        log.info("멈춤")
    return 0


if __name__ == "__main__":
    sys.exit(main())
