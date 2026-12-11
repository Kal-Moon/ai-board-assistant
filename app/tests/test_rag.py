import json

import pytest

import config
from llm import fake
import rag
from rag import IndexNotReady
from rag import INSUFFICIENT_ANSWER, answer_question
from rag import search_chunks, search_posts

QUESTION = "프로세스와 스레드의 문맥 교환 비용 차이"


def test_search_finds_the_related_post(board):
    posts = search_posts(QUESTION, 3)
    assert posts[0]["post_id"] == board["thread"]
    assert posts[0]["score"] > posts[-1]["score"]
    assert len({post["post_id"] for post in posts}) == len(posts)


def test_search_fails_when_index_is_empty(conn):
    with pytest.raises(IndexNotReady):
        search_chunks(QUESTION)


def test_answer_uses_only_retrieved_posts_as_sources(board, monkeypatch):
    monkeypatch.setattr(config, "RAG_MIN_SCORE", 0.0)
    fake.push(json.dumps({"answer": "스레드는 주소 공간을 공유합니다. [게시글 1]", "used_post_ids": [board["thread"], 999]}))

    result = answer_question(QUESTION)

    assert result["insufficient"] is False
    assert result["answer"].startswith("스레드는 주소 공간을 공유합니다.")
    assert [source["post_id"] for source in result["sources"]] == [board["thread"]]
    assert result["sources"][0]["title"] == "프로세스와 스레드의 차이가 궁금합니다"

    prompt = fake.calls[0]["messages"][1]["content"]
    assert f"[게시글 {board['thread']}]" in prompt
    assert "TLB를 비우지 않습니다" in prompt


def test_answer_is_insufficient_without_calling_llm_when_scores_are_low(board, monkeypatch):
    monkeypatch.setattr(config, "RAG_MIN_SCORE", 0.99)

    result = answer_question("전혀 관계없는 질문")

    assert result == {"answer": INSUFFICIENT_ANSWER, "sources": [], "insufficient": True}
    assert fake.calls == []


def test_answer_is_insufficient_when_model_says_so(board, monkeypatch):
    monkeypatch.setattr(config, "RAG_MIN_SCORE", 0.0)
    fake.push(json.dumps({"answer": "자료만으로는 답할 수 없습니다.", "used_post_ids": [], "insufficient": True}))

    result = answer_question(QUESTION)

    assert result == {"answer": "자료만으로는 답할 수 없습니다.", "sources": [], "insufficient": True}


def test_answer_falls_back_to_raw_text_when_reply_is_not_json(board, monkeypatch):
    monkeypatch.setattr(config, "RAG_MIN_SCORE", 0.0)
    fake.push("JSON이 아닌 답변입니다.")

    result = answer_question(QUESTION)

    assert result["answer"] == "JSON이 아닌 답변입니다."
    assert result["sources"]


def test_each_embedding_model_has_its_own_collection(board, conn, monkeypatch):
    first = rag.collection_name()
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "other/embed-model:v2")

    assert rag.collection_name() == "posts-other-embed-model-v2"
    with pytest.raises(IndexNotReady):
        search_chunks(QUESTION)

    rag.rebuild(conn)
    assert search_posts(QUESTION, 1)[0]["post_id"] == board["thread"]

    monkeypatch.setattr(config, "EMBEDDING_MODEL", "fake-embed")
    assert rag.collection_name() == first
    assert search_posts(QUESTION, 1)[0]["post_id"] == board["thread"]


def test_new_post_and_comment_are_indexed(client, make_post):
    post = make_post(title="데드락 조건", body="교착 상태가 생기는 네 가지 조건이 궁금합니다.", tags=["OS"])
    assert post["indexed"] is True
    assert rag.store_count() == 1

    response = client.post(
        f"/api/posts/{post['id']}/comments", json={"author": "mentor01", "body": "은행원 알고리즘으로 회피할 수 있습니다."}
    )
    assert response.get_json()["indexed"] is True

    hits = search_chunks("은행원 알고리즘")
    assert hits[0]["chunk_type"] == "comments"
    assert rag.store_count() == 2


def test_post_is_saved_even_if_indexing_fails(client, monkeypatch):
    monkeypatch.setattr(config, "EMBEDDING_API_FORMAT", "unknown-format")
    monkeypatch.setattr(config, "EMBEDDING_API_KEY", "key")

    response = client.post("/api/posts", json={"title": "제목", "body": "본문", "author": "student01"})

    assert response.status_code == 201
    assert response.get_json()["indexed"] is False
    assert client.get("/api/posts").get_json()["total"] == 1


def test_ask_api(client, board, monkeypatch):
    monkeypatch.setattr(config, "RAG_MIN_SCORE", 0.0)
    fake.push(json.dumps({"answer": "답변입니다.", "used_post_ids": [board["thread"]]}))

    response = client.post("/api/rag/ask", json={"question": QUESTION, "top_k": 3})

    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == {"answer", "sources", "insufficient"}
    assert set(data["sources"][0]) == {"post_id", "title", "score"}


@pytest.mark.parametrize("payload", [{}, {"question": "  "}, {"question": "가" * 1001}, {"question": "질문", "top_k": 0}])
def test_ask_api_rejects_invalid_input(client, payload):
    response = client.post("/api/rag/ask", json=payload)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "INVALID_INPUT"


def test_ask_api_reports_empty_index(client):
    response = client.post("/api/rag/ask", json={"question": QUESTION})
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "INDEX_NOT_READY"


def test_reindex_api(client, make_post):
    make_post()
    make_post(title="TCP", body="handshake")
    rag.store_reset()

    response = client.post("/api/rag/reindex")

    assert response.status_code == 200
    assert response.get_json() == {"posts": 2, "chunks": 2, "collection": "posts-fake-embed"}
    assert rag.store_count() == 2
