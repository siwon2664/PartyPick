"""비밀값 읽기: 환경 변수 → 없으면 ENV_FILE 또는 저장소 루트의 .env."""
import os
from pathlib import Path


def env(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    path = Path(os.environ.get("ENV_FILE", Path(__file__).resolve().parents[1] / ".env"))
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip("'\"")
    raise RuntimeError(f"{name}가 없어요. 환경 변수나 .env에 넣어 주세요")
