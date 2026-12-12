from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import rag
from app.database import list_all_chunks, search_fts_trigram
from app.main import app
from app.seed import seed_database

KEYWORDS = [
    "프로세스",
    "스레드",
    "컨텍스트",
    "tcp",
    "handshake",
    "chunk",
    "rag",
    "다익스트라",
    "데드락",
    "마라탕",
]


@pytest.fixture()
def rag_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_rag.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    seed_database(db_path=db_file)

    captured_task_types: list[str] = []

    def fake_embed_texts(
        texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        captured_task_types.append(task_type)
        vectors: list[list[float]] = []
        for text in texts:
            lower = text.lower()
            vectors.append([float(lower.count(word)) for word in KEYWORDS])
        return vectors

    monkeypatch.setattr(rag, "embed_texts", fake_embed_texts)

    captured_prompts: list[dict[str, str | None]] = []

    def fake_ask_llm(prompt: str, system_prompt: str | None = None) -> str:
        captured_prompts.append({"prompt": prompt, "system_prompt": system_prompt})
        return "게시글 근거를 바탕으로 정리한 테스트 답변입니다."

    monkeypatch.setattr(rag, "ask_llm", fake_ask_llm)

    with TestClient(app) as test_client:
        yield test_client, db_file, captured_prompts, captured_task_types


def test_build_post_document_includes_title_tags_body_and_comments():
    doc = rag.build_post_document(
        {
            "id": 1,
            "title": "프로세스와 스레드",
            "tags": ["OS", "스레드"],
            "body": "메모리 공유 영역이 헷갈립니다.",
            "comments": [{"author": "지연", "body": "Heap은 공유하고 Stack은 독립입니다."}],
        }
    )
    assert "제목: 프로세스와 스레드" in doc
    assert "태그: OS, 스레드" in doc
    assert "메모리 공유 영역이 헷갈립니다." in doc
    assert "지연: Heap은 공유하고 Stack은 독립입니다." in doc


def test_chunk_text_splits_long_text_with_overlap():
    long_text = " ".join(f"문장{i:03d}" for i in range(200))
    chunks = rag.chunk_text(long_text, chunk_size=200, chunk_overlap=40)
    assert len(chunks) > 2
    assert all(len(chunk) <= 200 for chunk in chunks)
    tail_token = chunks[0].split()[-1]
    assert tail_token in chunks[1]


def test_cosine_similarity_basic():
    assert rag.cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert rag.cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert rag.cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


def test_extract_query_terms_strips_korean_particles_and_preserves_acronyms():
    terms = rag.extract_query_terms("프로세스와 스레드에서 CR3 레지스터와 422 코드가 뭐야?")
    lowered = [t.lower() for t in terms]
    assert "프로세스" in lowered
    assert "스레드" in lowered
    assert "cr3" in lowered
    assert "422" in lowered
    assert "뭐야" not in lowered


def test_rag_ask_returns_grounded_answer_and_sources(rag_client):
    test_client, db_file, captured_prompts, captured_task_types = rag_client

    res = test_client.post(
        "/api/rag/ask",
        json={"question": "프로세스와 스레드 컨텍스트 차이가 뭐야?", "top_k": 3},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["grounded"] is True
    assert data["answer"] == "게시글 근거를 바탕으로 정리한 테스트 답변입니다."
    assert 1 <= len(data["sources"]) <= 3
    assert all("post_id" in src and "title" in src for src in data["sources"])
    assert any("스레드" in src["title"] for src in data["sources"])

    chunks = list_all_chunks(db_path=db_file)
    assert len(chunks) >= 30
    assert "RETRIEVAL_DOCUMENT" in captured_task_types
    assert "RETRIEVAL_QUERY" in captured_task_types

    assert len(captured_prompts) == 1
    assert "프로세스와 스레드 컨텍스트 차이가 뭐야?" in captured_prompts[0]["prompt"]
    assert "[참고 1 |" in captured_prompts[0]["prompt"]


def test_hybrid_search_boosts_exact_keyword_match_over_vector_only(rag_client):
    _, db_file, _, _ = rag_client

    # In fake_embed_texts, "CR3" is not in KEYWORDS, while "프로세스" matches multiple OS posts equally.
    # Vector-only scores post #1 higher or tied, whereas hybrid FTS5+RRF boosts post #2 containing "CR3".
    hybrid_hits = rag.search_chunks(
        "프로세스 CR3 레지스터",
        top_k=3,
        db_path=db_file,
        mode="hybrid",
    )
    assert len(hybrid_hits) >= 1
    assert "컨텍스트 스위칭" in hybrid_hits[0]["title"]
    assert hybrid_hits[0]["fts_rank"] == 1

    # Also verify vector mode works cleanly via API
    vector_hits = rag.search_chunks(
        "프로세스와 스레드 컨텍스트",
        top_k=3,
        db_path=db_file,
        mode="vector",
    )
    assert len(vector_hits) >= 1


def test_rag_ask_returns_insufficient_evidence_for_unrelated_question(rag_client):
    test_client, _, captured_prompts, _ = rag_client

    res = test_client.post(
        "/api/rag/ask",
        json={"question": "오늘 점심으로 추천할 만한 맛집 메뉴가 있나요?"},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["grounded"] is False
    assert data["sources"] == []
    assert "게시판에 없는 내용" in data["answer"]
    assert captured_prompts == []


def test_rag_ask_hides_sources_when_llm_refuses(rag_client, monkeypatch: pytest.MonkeyPatch):
    test_client, _, _, _ = rag_client
    monkeypatch.setattr(
        rag,
        "ask_llm",
        lambda prompt, system_prompt=None: "해당 질문은 게시판에 없는 내용이라 답변하기 어렵습니다.",
    )

    res = test_client.post(
        "/api/rag/ask",
        json={"question": "프로세스와 스레드 컨텍스트와 무관한 사적인 질문"},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["grounded"] is False
    assert data["sources"] == []
    assert "게시판에 없는 내용" in data["answer"]


def test_index_sync_on_create_update_comment_and_delete(rag_client):
    test_client, db_file, _, _ = rag_client

    create_res = test_client.post(
        "/api/posts",
        json={
            "title": "마라탕 맛집 정리",
            "body": "초기 내용",
            "author": "sk",
            "tags": ["맛집"],
        },
    )
    assert create_res.status_code == 201
    post_id = create_res.json()["id"]

    chunks = [c for c in list_all_chunks(db_path=db_file) if c["post_id"] == post_id]
    assert len(chunks) == 1
    assert chunks[0]["post_title"] == "마라탕 맛집 정리"
    assert any(r["post_id"] == post_id for r in search_fts_trigram(["마라탕"], db_path=db_file))

    comment_res = test_client.post(
        f"/api/posts/{post_id}/comments",
        json={"author": "테스터", "body": "마라탕 2단계 추천합니다."},
    )
    assert comment_res.status_code == 201
    chunks = [c for c in list_all_chunks(db_path=db_file) if c["post_id"] == post_id]
    assert "마라탕 2단계 추천합니다." in chunks[0]["content"]
    assert any(r["post_id"] == post_id for r in search_fts_trigram(["2단계"], db_path=db_file))

    update_res = test_client.put(
        f"/api/posts/{post_id}",
        json={"title": "수정된 마라탕 가이드", "body": "변경된 본문", "tags": ["음식"]},
    )
    assert update_res.status_code == 200
    chunks = [c for c in list_all_chunks(db_path=db_file) if c["post_id"] == post_id]
    assert chunks[0]["post_title"] == "수정된 마라탕 가이드"
    assert "변경된 본문" in chunks[0]["content"]

    delete_res = test_client.delete(f"/api/posts/{post_id}")
    assert delete_res.status_code == 204
    chunks = [c for c in list_all_chunks(db_path=db_file) if c["post_id"] == post_id]
    assert chunks == []
    assert not any(r["post_id"] == post_id for r in search_fts_trigram(["마라탕"], db_path=db_file))


def test_rag_ask_returns_503_when_api_key_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "no_key.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    seed_database(db_path=db_file)

    with TestClient(app) as test_client:
        res = test_client.post("/api/rag/ask", json={"question": "프로세스와 스레드 차이"})
        assert res.status_code == 503
        assert "GEMINI_API_KEY" in res.json()["detail"]
