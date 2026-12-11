"""환경 변수(.env)에서 설정을 읽는다. 기본값으로도 동작하고, 필요한 값만 .env에서 바꾼다."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR.parent / ".env")  # .env는 저장소 루트에 둔다(.env.example 옆)


def _str(name, default=""):
    return (os.environ.get(name) or default).strip()


def _int(name, default):
    return int(_str(name, str(default)))


def _float(name, default):
    return float(_str(name, str(default)))


def _path(name, default):
    value = Path(_str(name, default))
    return value if value.is_absolute() else BASE_DIR / value


# 저장소
DATABASE_PATH = _path("DATABASE_PATH", "board.db")
CHROMA_PATH = _path("CHROMA_PATH", "chroma_data")
SCHEMA_PATH = BASE_DIR / "schema.sql"

# 세션 쿠키(조회수 중복 방지) 서명 키. 비워 두면 처음 실행할 때 SECRET_KEY_PATH 파일에 만들어 두고 계속 쓴다.
SECRET_KEY = _str("SECRET_KEY")
SECRET_KEY_PATH = BASE_DIR / ".secret_key"
# HTTPS로 서비스할 때 on. 켜면 브라우저가 http에서는 세션 쿠키를 보내지 않는다.
SESSION_COOKIE_SECURE = _str("SESSION_COOKIE_SECURE", "off").lower() == "on"

# LLM 연결
LLM_API_KEY = _str("LLM_API_KEY")
LLM_BASE_URL = _str("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_API_FORMAT = _str("LLM_API_FORMAT", "openai")
CHAT_MODEL = _str("CHAT_MODEL")
LLM_JSON_MODE = _str("LLM_JSON_MODE", "on").lower() != "off"

# 임베딩 연결. 따로 지정하지 않으면 LLM 설정을 그대로 쓴다.
EMBEDDING_MODEL = _str("EMBEDDING_MODEL")
EMBEDDING_API_KEY = _str("EMBEDDING_API_KEY", LLM_API_KEY)
EMBEDDING_BASE_URL = _str("EMBEDDING_BASE_URL", LLM_BASE_URL)
EMBEDDING_API_FORMAT = _str("EMBEDDING_API_FORMAT", LLM_API_FORMAT)

# RAG, Agent 조정값
RAG_TOP_K = _int("RAG_TOP_K", 5)
RAG_MIN_SCORE = _float("RAG_MIN_SCORE", 0.37)
DUP_HIGH_SCORE = _float("DUP_HIGH_SCORE", 0.55)
DUP_MEDIUM_SCORE = _float("DUP_MEDIUM_SCORE", 0.40)
CHUNK_SIZE = _int("CHUNK_SIZE", 500)
CHUNK_OVERLAP = _int("CHUNK_OVERLAP", 80)
AGENT_MAX_STEPS = _int("AGENT_MAX_STEPS", 6)
