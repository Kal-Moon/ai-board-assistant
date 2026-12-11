import json

import pytest

import config
from llm import LLMError
from llm import fake
from tools import TOOLS, call_tool, tool_definitions


def call(conn, name, args):
    return call_tool(conn, name, args, caller="test")


def error_code(result):
    assert result["ok"] is False
    return result["error"]["code"]


def test_search_posts_by_keyword_tag_and_date(board, conn):
    by_keyword = call(conn, "search_posts", {"keyword": "스레드 프로세스"})
    assert [post["post_id"] for post in by_keyword["data"]["posts"]] == [board["thread"]]
    assert by_keyword["data"]["count"] == 1

    by_tag = call(conn, "search_posts", {"tags": ["tcp", "DP"]})
    assert [post["post_id"] for post in by_tag["data"]["posts"]] == [board["tcp"], board["dp"]]

    by_date = call(conn, "search_posts", {"date_from": "2026-12-08", "date_to": "2026-12-08"})
    assert [post["post_id"] for post in by_date["data"]["posts"]] == [board["thread"]]

    post = by_date["data"]["posts"][0]
    assert set(post) == {"post_id", "title", "author", "tags", "created_at", "comment_count", "snippet"}
    assert post["comment_count"] == 2


def test_search_posts_ignores_blank_optional_arguments(board, conn):
    result = call(conn, "search_posts", {"keyword": "", "tags": [], "date_from": "2026-12-09", "limit": None})
    assert [post["post_id"] for post in result["data"]["posts"]] == [board["tcp"]]


@pytest.mark.parametrize(
    "args, expected",
    [
        ({}, "하나 이상"),
        ({"date_from": "12/01"}, "YYYY-MM-DD"),
        ({"date_from": "2026-02-30"}, "YYYY-MM-DD"),
        ({"date_from": "2026-12-10", "date_to": "2026-12-01"}, "date_to"),
        ({"keyword": "가", "limit": 21}, "limit"),
        ({"keyword": "가", "unknown": 1}, "unknown"),
    ],
)
def test_search_posts_rejects_invalid_input(conn, args, expected):
    result = call(conn, "search_posts", args)
    assert error_code(result) == "INVALID_INPUT"
    assert expected in result["error"]["message"]


def test_get_post(board, conn):
    result = call(conn, "get_post", {"post_id": str(board["thread"])})
    assert result["ok"] is True
    assert result["tool"] == "get_post"
    assert result["data"]["post"]["title"] == "프로세스와 스레드의 차이가 궁금합니다"
    assert len(result["data"]["post"]["comments"]) == 2


def test_get_post_not_found(conn):
    result = call(conn, "get_post", {"post_id": 999})
    assert error_code(result) == "NOT_FOUND"
    assert "999" in result["error"]["message"]


@pytest.mark.parametrize("args", [{}, {"post_id": "abc"}, {"post_id": 0}, {"post_id": -3}, None, [1], "1"])
def test_get_post_rejects_invalid_input(conn, args):
    assert error_code(call(conn, "get_post", args)) == "INVALID_INPUT"


def test_unknown_tool(conn):
    result = call(conn, "delete_everything", {})
    assert error_code(result) == "UNKNOWN_TOOL"


def test_detect_duplicate_levels(board, conn, monkeypatch):
    args = {"title": "스레드와 프로세스 차이", "body": "프로세스와 스레드의 문맥 교환 비용이 왜 다른지 궁금합니다."}

    monkeypatch.setattr(config, "DUP_HIGH_SCORE", 0.0)
    high = call(conn, "detect_duplicate", args)["data"]
    assert high["level"] == "high"
    assert high["candidates"][0]["post_id"] == board["thread"]
    assert high["max_score"] == high["candidates"][0]["score"]
    assert set(high["candidates"][0]) == {"post_id", "title", "score"}

    monkeypatch.setattr(config, "DUP_HIGH_SCORE", 2.0)
    monkeypatch.setattr(config, "DUP_MEDIUM_SCORE", 0.0)
    assert call(conn, "detect_duplicate", args)["data"]["level"] == "medium"

    monkeypatch.setattr(config, "DUP_MEDIUM_SCORE", 2.0)
    assert call(conn, "detect_duplicate", args)["data"]["level"] == "low"


def test_detect_duplicate_errors(conn):
    assert error_code(call(conn, "detect_duplicate", {"body": "짧음"})) == "INVALID_INPUT"
    assert error_code(call(conn, "detect_duplicate", {"body": "색인이 비어 있을 때의 초안입니다."})) == "INDEX_NOT_READY"


def test_suggest_tags_cleans_model_output(board, conn):
    fake.push(json.dumps({"tags": ["os", "#Thread", "context-switch", "OS", 3, "x" * 40, "extra"]}))

    result = call(conn, "suggest_tags", {"body": "프로세스와 스레드의 문맥 교환 비용이 궁금합니다.", "max_tags": 3})

    assert result["data"] == {"tags": ["OS", "thread", "context-switch"], "existing": ["OS", "thread"]}
    prompt = fake.calls[0]["messages"][1]["content"]
    assert "OS" in prompt and "최대 3개" in prompt


def test_suggest_tags_reports_llm_failures(board, conn):
    fake.push(LLMError("연결 실패"))
    result = call(conn, "suggest_tags", {"body": "프로세스와 스레드의 차이가 궁금합니다."})
    assert error_code(result) == "LLM_ERROR"
    assert "연결 실패" in result["error"]["message"]

    fake.push("JSON 아님", "여전히 JSON 아님")
    assert error_code(call(conn, "suggest_tags", {"body": "프로세스와 스레드의 차이가 궁금합니다."})) == "LLM_ERROR"

    fake.push(json.dumps({"tags": []}))
    assert error_code(call(conn, "suggest_tags", {"body": "프로세스와 스레드의 차이가 궁금합니다."})) == "LLM_ERROR"


def test_summarize_thread(board, conn):
    fake.push(json.dumps({"summary": "문맥 교환 비용 차이를 물었고 TLB 때문이라는 답이 나왔다.", "key_points": ["TLB", "PCB와 TCB"]}))

    result = call(conn, "summarize_thread", {"post_id": board["thread"]})

    assert result["data"] == {
        "post_id": board["thread"],
        "title": "프로세스와 스레드의 차이가 궁금합니다",
        "summary": "문맥 교환 비용 차이를 물었고 TLB 때문이라는 답이 나왔다.",
        "key_points": ["TLB", "PCB와 TCB"],
        "comment_count": 2,
    }
    prompt = fake.calls[0]["messages"][1]["content"]
    assert "mentor01: 스레드는 주소 공간을 공유해서" in prompt


def test_summarize_thread_not_found_does_not_call_llm(conn):
    assert error_code(call(conn, "summarize_thread", {"post_id": 999})) == "NOT_FOUND"
    assert fake.calls == []


def test_create_post_draft(board, conn):
    fake.push(json.dumps({"title": " 문맥 교환 비용 질문 ", "body_outline": ["배경", "", "질문"], "tags": ["os", "new"]}))

    result = call(conn, "create_post_draft", {"topic": "문맥 교환 비용이 헷갈립니다", "notes": ""})

    assert result["data"] == {"title": "문맥 교환 비용 질문", "body_outline": ["배경", "질문"], "tags": ["OS", "new"]}
    assert error_code(call(conn, "create_post_draft", {"topic": "짧"})) == "INVALID_INPUT"


def test_rag_search(board, conn):
    result = call(conn, "rag_search", {"query": "SYN ACK 패킷 순서", "top_k": 2})

    results = result["data"]["results"]
    assert results[0]["post_id"] == board["tcp"]
    assert set(results[0]) == {"post_id", "title", "score", "excerpt"}
    assert not results[0]["excerpt"].startswith("[제목]")
    assert len(results) == 2


def test_every_call_is_logged(board, conn):
    call(conn, "get_post", {"post_id": board["thread"]})
    call(conn, "get_post", {"post_id": 999})
    call(conn, "get_post", {"post_id": "abc"})
    call_tool(conn, "nope", {"a": 1}, caller="agent", run_id=7)

    rows = [dict(row) for row in conn.execute("SELECT * FROM tool_logs ORDER BY id")]

    assert [(row["tool"], row["ok"], row["error_code"]) for row in rows] == [
        ("get_post", 1, None),
        ("get_post", 0, "NOT_FOUND"),
        ("get_post", 0, "INVALID_INPUT"),
        ("nope", 0, "UNKNOWN_TOOL"),
    ]
    assert [row["caller"] for row in rows] == ["test", "test", "test", "agent"]
    assert rows[3]["run_id"] == 7
    assert json.loads(rows[1]["args_json"]) == {"post_id": 999}
    assert rows[1]["error_message"]
    assert all(row["duration_ms"] >= 0 and row["created_at"] for row in rows)


def test_tool_definitions_use_simple_json_schema():
    definitions = tool_definitions()
    assert [definition["name"] for definition in definitions] == list(TOOLS)

    for definition in definitions:
        schema = definition["parameters"]
        assert definition["description"]
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        for prop in schema["properties"].values():
            assert "anyOf" not in prop and "title" not in prop
            assert prop["type"] in ("string", "integer", "array")
            assert prop["description"]

    search = tool_definitions(["search_posts"])[0]["parameters"]
    assert search["required"] == []
    assert search["properties"]["tags"]["items"] == {"type": "string"}
    assert tool_definitions(["get_post"])[0]["parameters"]["required"] == ["post_id"]


def test_summary_api(client, board):
    fake.push(json.dumps({"summary": "요약입니다.", "key_points": ["핵심"]}))
    response = client.post(f"/api/posts/{board['thread']}/summary")
    assert response.status_code == 200
    assert response.get_json()["summary"] == "요약입니다."

    missing = client.post("/api/posts/999/summary")
    assert missing.status_code == 404
    assert missing.get_json()["error"]["code"] == "NOT_FOUND"

    fake.push(LLMError("시간 초과"))
    failed = client.post(f"/api/posts/{board['thread']}/summary")
    assert failed.status_code == 502
    assert failed.get_json()["error"]["code"] == "LLM_ERROR"
