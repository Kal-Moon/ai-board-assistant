"""게시판 패키지. .env를 읽고 설정값을 둔다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path=ROOT / ".env"):
    """KEY=VALUE 줄만 읽는다. 이미 설정된 환경 변수가 우선한다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env()

DB_PATH = str(ROOT / os.environ.get("DB_PATH", "board.db"))
PORT = int(os.environ.get("PORT", 5000))
MAX_CONTENT_LENGTH = 64 * 1024  # 요청 본문 상한
