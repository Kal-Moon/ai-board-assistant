"""설정 값 모음. 비밀 값은 코드에 쓰지 말고 .env 에서 읽는다. (완성)"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SQLALCHEMY_DATABASE_URI = (
        f"mysql+pymysql://{os.getenv('DB_USER', 'root')}:{os.getenv('DB_PASSWORD', '')}"
        f"@{os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '3306')}"
        f"/{os.getenv('DB_NAME', 'qna_board')}?charset=utf8mb4"  # utf8mb4: 이모지 저장용
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = os.getenv("SQL_ECHO", "0") == "1"  # 1이면 실행 SQL 콘솔 출력

    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")

    # TODO(D2~D4): AI 관련 설정
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")  # genai.Client() 가 환경변수에서 자동으로 읽음
    LLM_MODEL = os.getenv("LLM_MODEL") or "gemini-4-hydrogen"  # .env 에 비어 있어도 기본값 사용
    VECTOR_DB_PATH = os.getenv("VECTOR_DB_PATH", "./chroma_data")

    # RAG 청킹 (app/ai/rag/chunker.py 참고)
    CHUNK_SIZE = int(os.getenv("CHUNK_SIZE") or 800)      # 청크 최대 글자 수
    CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP") or 100)  # 이어지는 청크끼리 겹치는 글자 수
    CHUNK_MODE = os.getenv("CHUNK_MODE") or "split"       # split: 질문/답변 따로, single: 합쳐서
    MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8001/mcp")
    # 1 이면 Agent 가 MCP 서버의 도구를 씀. 서버에 못 붙으면 로컬 도구로 대체 (app/ai/agent/runner.py)
    USE_MCP = os.getenv("USE_MCP", "0") == "1"

    EMBED_MODEL = os.getenv("EMBED_MODEL")
