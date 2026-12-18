"""컴퓨터가 개발할 준비가 됐는지 확인한다. 파이썬 기본 기능만 써서 설치 전에도 돈다.

    python infra/check_setup.py --role B --fix-env                  .env에 빠진 항목을 채운다 (비밀번호는 새로 만든다)
    python infra/check_setup.py --role B                            전체 확인
    python infra/check_setup.py --role A --b-host partypick-b.xxxx.ts.net   A의 접속 주소를 B 컴퓨터로 바꾼다

키와 비밀번호는 화면에 찍지 않는다. 항목 이름만 보여 준다.
"""

import argparse
import csv
import hashlib
import json
import re
import secrets
import socket
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API_KEYS = ["GMS_KEY", "STEAM_API_KEY", "TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "CHZZK_CLIENT_ID",
            "CHZZK_CLIENT_SECRET", "SOOP_CLIENT_ID", "SOOP_CLIENT_SECRET"]
GENERATED = ["POSTGRES_PASSWORD", "AIRFLOW_ADMIN_PASSWORD", "AIRFLOW_SECRET_KEY", "DJANGO_SECRET_KEY"]
GMS_LATER = ["GMS_BASE_URL", "GMS_CHAT_MODEL", "GMS_EMBEDDING_MODEL"]
LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")

problems = []


def say(ok, text):
    """ok: True 통과, False 문제, None 참고."""
    print({True: "[통과]", False: "[문제]", None: "[참고]"}[ok], text)
    if ok is False:
        problems.append(text)


def parse(text):
    pairs = (LINE.match(line) for line in text.splitlines())
    return {m[1]: m[2].strip().strip("'\"") for m in pairs if m}


def read(path):
    return path.read_text(encoding="utf-8-sig")


def set_values(text, values):
    """이미 있는 항목은 그 줄을 바꾸고, 없는 항목은 끝에 더한다."""
    lines, left = text.splitlines(), dict(values)
    for i, line in enumerate(lines):
        m = LINE.match(line)
        if m and m[1] in left:
            lines[i] = f"{m[1]}={left.pop(m[1])}"
    return "\n".join(lines + [f"{k}={v}" for k, v in left.items()]) + "\n"


def update_env(args):
    path = ROOT / ".env"
    text = read(path)
    have, changes = parse(text), {}
    if args.fix_env:
        for name, default in parse(read(ROOT / ".env.example")).items():
            if name in have and (have[name] or name not in GENERATED):
                continue
            if name in GENERATED:
                if args.role == "A":
                    say(False, f"{name} 없음. B가 채운 .env를 드라이브에서 다시 받으세요 (여기서 만들면 B와 달라짐)")
                    continue
                default = secrets.token_hex(16)
            changes[name] = default
    if args.b_host:
        changes["B_TAILNET_HOST"] = args.b_host
        if args.role == "A":
            changes.update(POSTGRES_HOST=args.b_host, KAFKA_BOOTSTRAP_SERVERS=f"{args.b_host}:9094",
                           ES_URL=f"http://{args.b_host}:9200")
    if changes:
        path.write_text(set_values(text, changes), encoding="utf-8", newline="\n")
        say(None, ".env에서 바꾼 항목: " + ", ".join(changes))


def check_env():
    env = parse(read(ROOT / ".env"))
    empty = [k for k in API_KEYS + GENERATED if not env.get(k)]
    say(not empty, ".env 인증키와 비밀번호" + (f" 비어 있음: {', '.join(empty)}" if empty else f" {len(API_KEYS + GENERATED)}개 있음"))
    later = [k for k in GMS_LATER if not env.get(k)]
    if later:
        say(None, f"아직 안 정한 GMS 항목: {', '.join(later)}")
    return env


def check_data(fast):
    manifest = DATA / "manifest.csv"
    if not manifest.exists():
        say(False, "공유 데이터 없음. 압축을 data/ 에 풀어 주세요 (data/manifest.csv가 보이면 맞음)")
        return
    bad, rows = [], list(csv.DictReader(manifest.open(encoding="utf-8-sig", newline="")))
    for row in rows:
        path = DATA / row["file"]
        if not path.exists():
            bad.append(row["file"] + " (없음)")
        elif path.stat().st_size != int(row["bytes"]):
            bad.append(row["file"] + " (크기 다름)")
        elif not fast:
            digest = hashlib.sha256()
            with path.open("rb") as file:
                while chunk := file.read(1 << 20):
                    digest.update(chunk)
            if digest.hexdigest() != row["sha256"]:
                bad.append(row["file"] + " (내용 다름)")
    say(not bad, f"공유 데이터 {len(rows)}개 파일" + (f" 중 문제: {', '.join(bad)}" if bad else " 정상"))


def connect(host, port):
    return socket.create_connection((host, port), timeout=5)


def check_postgres(host, port):
    # SSL 요청을 보내면 PostgreSQL은 S 또는 N 한 글자로 답한다.
    with connect(host, port) as s:
        s.sendall(struct.pack("!ii", 8, 80877103))
        if s.recv(1) not in (b"S", b"N"):
            raise OSError("PostgreSQL이 아닌 답")


def check_elasticsearch(host, port):
    with connect(host, port) as s:
        s.sendall(f"GET / HTTP/1.0\r\nHost: {host}\r\n\r\n".encode())
        data = b""
        while part := s.recv(4096):
            data += part
    version = json.loads(data.split(b"\r\n\r\n", 1)[1])["version"]["number"]
    if not version.startswith("8."):
        raise OSError(f"Elasticsearch 버전 {version}")


def recv_exact(s, size):
    data = b""
    while len(data) < size:
        part = s.recv(size - len(data))
        if not part:
            raise OSError("Kafka가 답하지 않음")
        data += part
    return data


def check_kafka(host, port):
    """Kafka에 붙어 "다시 오라"고 알려 주는 주소(advertised)를 읽고, 그 주소로도 붙어 본다."""
    client = b"check"
    body = struct.pack("!hhih", 3, 1, 1, len(client)) + client + struct.pack("!i", 0)   # Metadata v1, 토픽 없음
    with connect(host, port) as s:
        s.sendall(struct.pack("!i", len(body)) + body)
        data = recv_exact(s, struct.unpack("!i", recv_exact(s, 4))[0])
    count, pos = struct.unpack("!i", data[4:8])[0], 8
    if count < 1:
        raise OSError("브로커가 없음")
    size = struct.unpack("!h", data[pos + 4:pos + 6])[0]
    name = data[pos + 6:pos + 6 + size].decode()
    advertised = (name, struct.unpack("!i", data[pos + 6 + size:pos + 10 + size])[0])
    if advertised != (host, port):
        raise OSError(f"Kafka가 알려 준 주소가 {advertised[0]}:{advertised[1]}. "
                      "B 컴퓨터 .env의 B_TAILNET_HOST를 확인하고 kafka를 다시 띄우세요")


def check_services(env):
    host, _, port = env.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092").rpartition(":")
    es = re.match(r"https?://([^:/]+):(\d+)", env.get("ES_URL", "")) or ["", "127.0.0.1", "9200"]
    targets = [("PostgreSQL", check_postgres, env.get("POSTGRES_HOST") or "127.0.0.1", int(env.get("POSTGRES_PORT") or 5432)),
               ("Elasticsearch", check_elasticsearch, es[1], int(es[2])),
               ("Kafka", check_kafka, host, int(port))]
    for name, check, host, port in targets:
        try:
            check(host, port)
            say(True, f"{name} {host}:{port} 연결")
        except (OSError, ValueError, KeyError, IndexError, struct.error) as exc:
            say(False, f"{name} {host}:{port} 연결 안 됨 ({type(exc).__name__}: {exc})")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="컴퓨터 준비 상태 확인")
    p.add_argument("--role", choices=["A", "B"], required=True)
    p.add_argument("--fix-env", action="store_true", help=".env에 빠진 항목을 채운다")
    p.add_argument("--b-host", help="B 컴퓨터의 Tailscale 이름")
    p.add_argument("--fast", action="store_true", help="데이터는 크기만 본다")
    p.add_argument("--skip-services", action="store_true", help="Docker를 띄우기 전이면 연결 확인을 건너뛴다")
    args = p.parse_args()

    say(sys.version_info[:2] >= (3, 12), f"Python {sys.version_info.major}.{sys.version_info.minor} (Django 6.1에 3.12 이상이 필요함)")
    if not (ROOT / ".env").exists():
        say(False, f".env 없음. 드라이브에서 받아 {ROOT} 에 두세요")
    else:
        update_env(args)
        env = check_env()
        if not args.skip_services:
            check_services(env)
    check_data(args.fast)
    print(f"\n문제 {len(problems)}개" if problems else "\n준비 끝")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
