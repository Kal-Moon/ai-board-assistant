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
    LLM_API_KEY = os.getenv("LLM_API_KEY")
    LLM_MODEL = os.getenv("LLM_MODEL")
    VECTOR_DB_PATH = os.getenv("VECTOR_DB_PATH", "./chroma_data")
    MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8001/mcp")
