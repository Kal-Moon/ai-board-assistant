"""설정 상수와 .env 읽기 (설계 §4.3, §4.4 + 멀티 프로바이더 · 자동 폴백).

이 파일은 다른 모듈을 import하지 않는다. 모든 모듈이 읽는 파일이라 여기서 다른 모듈을 부르면 순환 import가 생기기 때문이다.
다른 모듈은 `import config` 뒤 `config.NAME`으로 읽는다. 테스트가 값을 바꿔 끼울 수 있게 하려는 것이다.
"""
# --- 풀이: '§4.3' 같은 번호는 이 저장소에 없는 설계 문서의 절 번호다. 이 파일은 모든 설정값을 한곳에 모아 둔 곳이다.
import os
from pathlib import Path

# 프로젝트 폴더 경로 (이 파일이 있는 폴더). 상대 경로를 이 기준으로 풀어 실행 위치와 상관없이 같은 파일을 쓰게 한다.
ROOT = Path(__file__).resolve().parent


# 역할: .env 파일의 KEY=VALUE 줄을 환경 변수로 넣는다. 예: LLM_PROVIDER=gemini → os.environ["LLM_PROVIDER"] = "gemini"
def _load_env(path=ROOT / ".env"):
    # KEY=VALUE 줄만 읽는다. 이미 설정된 환경 변수가 우선한다 (python-dotenv 대신 표준 라이브러리 몇 줄)
    # --- 풀이: setdefault를 쓰므로 셸에서 먼저 설정한 값이 있으면 .env 값으로 덮어쓰지 않는다. 외부 패키지(python-dotenv)를 늘리지 않으려고 직접 짰다.
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# import되는 순간 한 번 실행된다. 그래서 아래 os.environ.get이 .env 값을 읽을 수 있다.
_load_env()

# RAG (§8) — 모두 목표값
# --- 풀이: '목표값'은 설계에서 정한 값이라는 뜻이다. 측정으로 정한 값은 아래 '실측 보정값' 묶음뿐이다.
# RAG 조각 길이(글자 수)와 앞 조각과 겹치는 길이. 겹치게 자르면 문장이 경계에서 잘려도 앞뒤 조각 중 한쪽에는 끊기지 않고 들어간다.
CHUNK_SIZE = 500
CHUNK_OVERLAP = 100
SHORT_DOC_LIMIT = 500
SENTENCE_LOOKBACK = 80          # chunk 끝에서 문장 끝을 찾는 범위
# TOP_K_CHUNKS: 검색할 조각 수, TOP_POSTS: 답의 근거로 넘길 글 수
TOP_K_CHUNKS = 5
TOP_POSTS = 3
PROMPT_CHAR_LIMIT = 4000        # 참고 글 블록, 요약 입력의 상한
SNIPPET_CHARS = 300
HYBRID_LEXICAL_BOOST = 0.12     # 하이브리드 순위 보정 (코사인 score 자체는 보정 전 순수 벡터 유사도 유지)
# --- 풀이: 순위를 정할 때만 BM25(단어 일치) 점수를 0.12배 섞는다. 근거 판정(EVIDENCE_THRESHOLD)에는 섞지 않은 순수 벡터 점수를 쓴다.
RRF_K = 60                      # RRF(Reciprocal Rank Fusion) 순위 융합 상수
# --- 풀이: RRF는 '순위 1등 → 1/(60+1)'처럼 순위를 점수로 바꿔 더하는 방식이다. 60을 고른 이유는 코드에 적혀 있지 않다.
PARENT_CONTEXT_EXPAND = True    # Small-to-Big: 청크 검색 후 부모 게시글 전체 문맥 확장
# --- 풀이: 'Small-to-Big'은 검색은 작은 조각으로 하고, LLM에게는 그 조각이 속한 글 전체를 넘기는 방식이다.
QUERY_CACHE_SIZE = 128          # 동일 질문 임베딩 재사용 캐시
RELATED_POSTS_LIMIT = 4         # 게시글 상세 유사글 추천 개수 (임베딩 재사용, LLM 호출 0회)
SEMANTIC_CACHE_THRESHOLD = 0.85 # 신경망 의미 캐시(qa_cache) 적중 기준 (비슷한 질문이면 LLM 0회 즉시 응답)
# --- 풀이: 캐시된 질문과 벡터 유사도가 0.85 이상이면 같은 질문으로 보고 저장된 답을 쓴다.

# gemini-embedding-2 실측 보정값 (python -m ai.rag --calibrate, 2026-12-12)
# 인-도메인 0.7519~0.8371 vs 아웃-오브-도메인 0.4968~0.6129 → EVIDENCE_THRESHOLD=0.65
# 중복 초안 프로브 high=0.8076 / low=0.7329 → DUP_HIGH=0.78, DUP_MEDIUM=0.70
# --- 풀이: 위 주석은 보정 결과 권장값을 0.65로 적었는데 아래 실제 값은 0.55다. 두 값이 다른 이유는 코드에 적혀 있지 않다.
# --- 0.55로 낮추면 근거를 더 쉽게 인정한다. 그만큼 위 주석의 아웃-오브-도메인 최고 점수(0.6129)보다 낮아져서 상관없는 질문에도 답할 수 있다.
# 가장 비슷한 조각의 벡터 점수가 이보다 낮으면 '근거 없음'으로 보고 LLM을 부르지 않는다
EVIDENCE_THRESHOLD = 0.55
# 중복 글 판정 기준: 0.78 이상 high, 0.70 이상 medium, 그 밖 low (mcp_tools.detect_duplicate)
DUP_HIGH = 0.78
DUP_MEDIUM = 0.70

# Agent (§10.5)
# --- 풀이: Agent 반복 최대 5단계, tool 하나당 최대 2번, tool 결과는 2,000자까지만 모델에게 넘긴다.
MAX_STEPS = 5
MAX_CALLS_PER_TOOL = 2
RESULT_CHAR_LIMIT = 2000

# LLM 경계 (§7) — 기본 공급자 + 채팅/임베딩 분리 + 자동 폴백 지원
# --- 풀이: 채팅 모델과 임베딩 모델을 다른 공급자로 둘 수 있고, 1순위가 실패하면 예비 모델로 넘어간다(ai/llm_client.py).
LLM_TIMEOUT_SEC = 30
# 임베딩 API 한 번에 보낼 문장 수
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
# DB 파일 경로: .env의 DB_PATH(기본 board.db)를 프로젝트 폴더 기준으로 붙인다
DB_PATH = str(ROOT / os.environ.get("DB_PATH", "board.db"))
# DB가 다른 프로세스에 잠겨 있을 때 기다리는 최대 초
DB_BUSY_TIMEOUT_SEC = 5

# 웹 (§6.5)
# 요청 본문 최대 64KB. 더 크면 Flask가 거절한다.
MAX_CONTENT_LENGTH = 64 * 1024
TRUST_PROXY = os.environ.get("TRUST_PROXY", "").lower() in ("1", "true", "yes")  # 리버스 프록시 뒤일 때만 X-Forwarded-For 신뢰
# --- 풀이: 리버스 프록시(nginx 등) 뒤에서는 접속 IP가 프록시 IP로 보여 진짜 IP를 X-Forwarded-For 헤더에서 읽어야 한다. 프록시가 없는데 이 헤더를 믿으면 누구나 IP를 속일 수 있어서 기본은 끔이다.

# 로그 (§9.3)
# 로그에 남길 최대 길이: 인자 500자, 결과 200자
LOG_ARG_CHARS = 500
LOG_RESULT_CHARS = 200
