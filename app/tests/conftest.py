import pytest

import config
import db
from app import create_app
from llm import fake
import rag


@pytest.fixture(autouse=True)
def fake_settings(monkeypatch, tmp_path):
    """모든 테스트가 실제 API 대신 fake 어댑터와 임시 저장소를 쓰게 한다."""
    values = {
        "DATABASE_PATH": tmp_path / "test.db",
        "CHROMA_PATH": tmp_path / "chroma",
        "SECRET_KEY": "test-secret",
        "LLM_API_FORMAT": "fake",
        "EMBEDDING_API_FORMAT": "fake",
        "LLM_API_KEY": "",
        "EMBEDDING_API_KEY": "",
        "CHAT_MODEL": "fake-chat",
        "EMBEDDING_MODEL": "fake-embed",
        "LLM_JSON_MODE": True,
        "RAG_TOP_K": 5,
        "RAG_MIN_SCORE": 0.3,
        "DUP_HIGH_SCORE": 0.7,
        "DUP_MEDIUM_SCORE": 0.5,
        "CHUNK_SIZE": 500,
        "CHUNK_OVERLAP": 80,
        "AGENT_MAX_STEPS": 6,
    }
    for name, value in values.items():
        monkeypatch.setattr(config, name, value)
    fake.reset()
    yield
    fake.reset()


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


@pytest.fixture
def conn():
    connection = db.connect()
    db.init_db(connection)
    yield connection
    connection.close()


@pytest.fixture
def make_post(client):
    def _make_post(**overrides):
        payload = {
            "title": "프로세스와 스레드 차이",
            "body": "둘의 차이가 헷갈립니다.",
            "author": "student01",
            "tags": ["OS", "thread"],
            **overrides,
        }
        response = client.post("/api/posts", json=payload)
        assert response.status_code == 201, response.get_json()
        return response.get_json()

    return _make_post


@pytest.fixture
def board(conn):
    """게시글 세 개가 들어 있고 색인까지 끝난 게시판. 게시글 ID를 이름으로 돌려준다."""
    thread_id = db.create_post(
        conn,
        "프로세스와 스레드의 차이가 궁금합니다",
        "프로세스는 독립된 주소 공간을 갖고 스레드는 스택만 따로 갖는다고 하는데 문맥 교환 비용은 왜 다른가요?",
        "student01",
        ["OS", "thread"],
        "2026-12-08T10:00:00",
    )
    db.add_comment(conn, thread_id, "mentor01", "스레드는 주소 공간을 공유해서 TLB를 비우지 않습니다.", "2026-12-08T11:00:00")
    db.add_comment(conn, thread_id, "student02", "PCB와 TCB에 저장하는 정보의 양도 다릅니다.", "2026-12-08T12:00:00")
    tcp_id = db.create_post(
        conn,
        "TCP 3-way handshake 순서 질문",
        "SYN, SYN-ACK, ACK 패킷을 주고받는 순서와 소켓 상태 변화가 헷갈립니다.",
        "student03",
        ["network", "TCP"],
        "2026-12-09T09:00:00",
    )
    dp_id = db.create_post(
        conn,
        "DP 점화식 세우는 방법",
        "동적 계획법 문제에서 상태 정의와 점화식을 어떻게 세우는지 모르겠습니다.",
        "student04",
        ["algorithm", "DP"],
        "2026-11-20T09:00:00",
    )
    rag.rebuild(conn)
    return {"thread": thread_id, "tcp": tcp_id, "dp": dp_id}
