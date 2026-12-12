"""설정 상수와 .env 읽기 (설계 §4.3, §4.4 + 멀티 프로바이더 · 자동 폴백).

이 파일은 다른 모듈을 import하지 않는다. 모든 모듈이 읽는 파일이라 여기서 다른 모듈을 부르면 순환 import가 생기기 때문이다.
다른 모듈은 `import config` 뒤 `config.NAME`으로 읽는다. 테스트가 값을 바꿔 끼울 수 있게 하려는 것이다.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_env(path=ROOT / ".env"):
    # KEY=VALUE 줄만 읽는다. 이미 설정된 환경 변수가 우선한다 (python-dotenv 대신 표준 라이브러리 몇 줄)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env()

# RAG (§8) — 모두 목표값
CHUNK_SIZE = 500
CHUNK_OVERLAP = 100
SHORT_DOC_LIMIT = 500
SENTENCE_LOOKBACK = 80          # chunk 끝에서 문장 끝을 찾는 범위
TOP_K_CHUNKS = 5
TOP_POSTS = 3
PROMPT_CHAR_LIMIT = 4000        # 참고 글 블록, 요약 입력의 상한
SNIPPET_CHARS = 300
HYBRID_LEXICAL_BOOST = 0.12     # 하이브리드 순위 보정 (코사인 score 자체는 보정 전 순수 벡터 유사도 유지)
RRF_K = 60                      # RRF(Reciprocal Rank Fusion) 순위 융합 상수
PARENT_CONTEXT_EXPAND = True    # Small-to-Big: 청크 검색 후 부모 게시글 전체 문맥 확장
QUERY_CACHE_SIZE = 128          # 동일 질문 임베딩 재사용 캐시
RELATED_POSTS_LIMIT = 4         # 게시글 상세 유사글 추천 개수 (임베딩 재사용, LLM 호출 0회)
SEMANTIC_CACHE_THRESHOLD = 0.85 # 신경망 의미 캐시(qa_cache) 적중 기준 (비슷한 질문이면 LLM 0회 즉시 응답)

# gemini-embedding-2 실측 보정값 (python -m ai.rag --calibrate, 2026-12-12)
# 인-도메인 0.7519~0.8371 vs 아웃-오브-도메인 0.4968~0.6129 → EVIDENCE_THRESHOLD=0.65
# 중복 초안 프로브 high=0.8076 / low=0.7329 → DUP_HIGH=0.78, DUP_MEDIUM=0.70
EVIDENCE_THRESHOLD = 0.55
DUP_HIGH = 0.78
DUP_MEDIUM = 0.70

# Agent (§10.5)
MAX_STEPS = 5
MAX_CALLS_PER_TOOL = 2
RESULT_CHAR_LIMIT = 2000

# LLM 경계 (§7) — 기본 공급자 + 채팅/임베딩 분리 + 자동 폴백 지원
LLM_TIMEOUT_SEC = 30
EMBED_BATCH = 32
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
CHAT_MODEL = os.environ.get("CHAT_MODEL", "")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "")

# 선택: 채팅/임베딩을 서로 다른 공급자(gemini / groq / ollama / openrouter / openai_compat)로 분리
CHAT_PROVIDER = os.environ.get("CHAT_PROVIDER", "")
CHAT_API_KEY = os.environ.get("CHAT_API_KEY", "")
CHAT_BASE_URL = os.environ.get("CHAT_BASE_URL", "")
CHAT_FALLBACK_MODELS = os.environ.get("CHAT_FALLBACK_MODELS", "")  # 예: gemini-3.1-flash-lite,gemini-2.5-flash-lite

# 선택: 1순위 공급자 전체가 429/시간초과/오류일 때 넘어갈 2순위 공급자 (예: groq 또는 로컬 ollama)
FALLBACK_CHAT_PROVIDER = os.environ.get("FALLBACK_CHAT_PROVIDER", "")
FALLBACK_CHAT_MODEL = os.environ.get("FALLBACK_CHAT_MODEL", "")
FALLBACK_CHAT_API_KEY = os.environ.get("FALLBACK_CHAT_API_KEY", "")
FALLBACK_CHAT_BASE_URL = os.environ.get("FALLBACK_CHAT_BASE_URL", "")

EMBED_PROVIDER = os.environ.get("EMBED_PROVIDER", "")
EMBED_API_KEY = os.environ.get("EMBED_API_KEY", "")
EMBED_BASE_URL = os.environ.get("EMBED_BASE_URL", "")

# DB (§5). 상대 경로는 프로젝트 폴더 기준으로 푼다: Flask와 MCP 서버가 다른 작업 폴더에서 떠도 같은 파일을 쓰게 하기 위함(§2.3)
DB_PATH = str(ROOT / os.environ.get("DB_PATH", "board.db"))
DB_BUSY_TIMEOUT_SEC = 5

# 웹 (§6.5)
MAX_CONTENT_LENGTH = 64 * 1024
TRUST_PROXY = os.environ.get("TRUST_PROXY", "").lower() in ("1", "true", "yes")  # 리버스 프록시 뒤일 때만 X-Forwarded-For 신뢰

# 로그 (§9.3)
LOG_ARG_CHARS = 500
LOG_RESULT_CHARS = 200
