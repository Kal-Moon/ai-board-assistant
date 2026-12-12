"""공통 래퍼와 tool 6개 (설계 §9, §12.1). 가짜 LLM."""
import inspect
import json

from ai import llm_client, mcp_server, mcp_tools
from db import database
from tests.fake_llm import fresh_db, no_backend

DRAFT = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"


def last_log():
    return database.tool_logs()[-1]


def test_validation_errors_and_one_log_row_each():
    fresh_db(index=False)
    cases = [
        ("get_post", {"post_id": 0}, "VALIDATION_ERROR", "post_id"),
        ("get_post", {"post_id": True}, "VALIDATION_ERROR", "post_id"),  # bool이 1로 통과하면 안 된다
        ("get_post", {"postId": 1}, "VALIDATION_ERROR", "postId"),
        ("get_post", {"_raw": "{깨진"}, "VALIDATION_ERROR", "_raw"),
        ("search_posts", {"days": 400}, "VALIDATION_ERROR", "days"),
        ("suggest_tags", {"body": "짧"}, "VALIDATION_ERROR", "body"),
    ]
    for i, (name, args, code, field) in enumerate(cases, 1):
        r = mcp_tools.run_tool(name, args)
        assert r["ok"] is False and r["error_code"] == code and r.get("field") == field, (name, args, r)
        assert len(database.tool_logs()) == i
        assert last_log()["status"] == "validation_error" and last_log()["trace_id"] == "standalone"
    assert mcp_tools.run_tool("get_post", {"post_id": 0})["message"] == "post_id는 1 이상의 정수여야 합니다"


def test_not_found_and_unknown_tool():
    fresh_db(index=False)
    r = mcp_tools.run_tool("get_post", {"post_id": 9999})
    assert r == {"ok": False, "error_code": "NOT_FOUND", "message": "9999번 게시글이 없습니다"}
    assert last_log()["status"] == "not_found"
    r = mcp_tools.run_tool("delete_post", {"post_id": 1})
    assert r["error_code"] == "UNKNOWN_TOOL" and last_log()["status"] == "validation_error"


def test_schema_required_matches_validation_and_mcp_wrappers():
    for name, spec in mcp_tools.TOOL_SPECS.items():
        required = mcp_tools.to_json_schema(spec)["required"]
        try:
            mcp_tools.validate(spec, {})
            missing_field = None
        except mcp_tools.ToolInputError as e:
            missing_field = e.field
        assert missing_field == (required[0] if required else None), name
    exposed = [n for n, s in mcp_tools.TOOL_SPECS.items() if s["mcp"]]
    assert [f.__name__ for f in mcp_server.WRAPPERS] == exposed and len(exposed) == 7
    for fn in mcp_server.WRAPPERS:
        params = inspect.signature(fn).parameters
        spec = mcp_tools.TOOL_SPECS[fn.__name__]
        assert set(params) == set(spec["params"]), fn.__name__
        assert sorted(n for n, p in params.items() if p.default is inspect.Parameter.empty) == \
            sorted(mcp_tools.to_json_schema(spec)["required"]), fn.__name__
        assert fn.__doc__ == spec["description"]


def test_mcp_wrapper_returns_json_text_and_drops_none():
    fresh_db(index=False)
    data = json.loads(mcp_server.search_posts(days=7))
    assert data["ok"] is True and len(data["data"]["posts"]) == 10  # limit None → 기본값 10
    assert json.loads(mcp_server.get_post(0))["error_code"] == "VALIDATION_ERROR"


def test_search_posts_weekly_counts():
    fresh_db(index=False)
    r = mcp_tools.run_tool("search_posts", {"days": 7, "limit": 20})
    assert len(r["data"]["posts"]) == 12
    counts = r["data"]["tag_counts"]
    assert counts["운영체제"] == 4 and counts["알고리즘"] == 3
    assert mcp_tools.run_tool("search_posts", {"keyword": "없는말없는말"})["data"]["posts"] == []  # 빈 결과는 오류가 아니다


def test_create_post_draft_and_output_check():
    fresh_db(index=False, script=[
        '{"title": "RAG chunk size 선정 기준 질문", "body": "[배경]\\nRAG 파이프라인 구현 중입니다.\\n[질문]\\n500자와 100자 overlap 기준이 궁금합니다.", "tags": ["RAG", "임베딩"], "checklist": ["유사 글 검색 여부 확인"]}',
        '{"title": "짧", "body": "짧음", "tags": ["하나"], "checklist": []}',
    ])
    r = mcp_tools.run_tool("create_post_draft", {"topic": "RAG chunk size 기준", "style": "question"})
    assert r["ok"] and r["data"]["title"] == "RAG chunk size 선정 기준 질문" and len(r["data"]["tags"]) == 2
    r = mcp_tools.run_tool("create_post_draft", {"topic": "RAG chunk size 기준"})
    assert r["error_code"] == "EXECUTION_ERROR"


def test_analyze_moderation_detects_heated_threads():
    fresh_db(index=False)
    r = mcp_tools.run_tool("analyze_moderation", {"days": 30, "min_comments": 2})
    assert r["ok"] and r["data"]["flagged_count"] >= 2
    top = r["data"]["flagged_threads"][0]
    assert top["severity"] == "high" and len(top["flagged_comments"]) >= 2
    r_missing = mcp_tools.run_tool("analyze_moderation", {"post_id": 9999})
    assert r_missing["error_code"] == "NOT_FOUND"


def test_summarize_thread_ok_and_output_check():
    fake = fresh_db(index=False, script=[
        '```json\n{"core_question": "스레드가 무엇을 공유하나", "flow": ["질문", "반론", "보충", "정리"], "conclusion": "스택은 따로"}\n```',
        '{"core_question": "q", "flow": [], "conclusion": "c"}',
    ])
    r = mcp_tools.run_tool("summarize_thread", {"post_id": 3})
    assert r["ok"] and r["data"]["post_id"] == 3 and len(r["data"]["flow"]) == 4
    assert "student09" in fake.calls[0]["messages"][1]["content"]
    r = mcp_tools.run_tool("summarize_thread", {"post_id": 3})
    assert r["error_code"] == "EXECUTION_ERROR" and "flow" in r["message"]
    assert len(fake.calls) == 2  # 규칙 위반이어도 LLM을 다시 부르지 않는다


def test_thread_text_notes_omitted_comments():
    fresh_db(index=False)
    text = mcp_tools.thread_text(database.get_post(3), 400)
    assert len(text) <= 400 + len("\n(뒤쪽 댓글 5개 생략)")
    assert "뒤쪽 댓글" in text and "생략" in text


def test_suggest_tags_rules():
    fresh_db(index=False, script=[
        '{"title_candidates": ["문맥 교환 비용은 왜 스레드 쪽이 작나요?"], "tags": ["운영체제", "#문맥교환", "캐시"]}',
        '{"title_candidates": ["t"], "tags": ["a", "b", "c", "d", "e", "f", "g"]}',
        '{"title_candidates": [""], "tags": ["a", "b"]}',
    ])
    r = mcp_tools.run_tool("suggest_tags", {"body": DRAFT})
    assert r["ok"] and r["data"]["tags"] == ["운영체제", "문맥교환", "캐시"] and r["data"]["new_tags"] == ["캐시"]
    r = mcp_tools.run_tool("suggest_tags", {"body": DRAFT})
    assert r["error_code"] == "EXECUTION_ERROR" and "7" in r["message"]
    r = mcp_tools.run_tool("suggest_tags", {"body": DRAFT, "title": ""})
    assert r["error_code"] == "EXECUTION_ERROR" and "제목 후보" in r["message"]


def test_detect_duplicate_levels():
    fresh_db(index=True)
    r = mcp_tools.run_tool("detect_duplicate", {"body": DRAFT})
    assert r["ok"] and r["data"]["level"] == "high"
    assert r["data"]["related"][0]["post_id"] in (1, 2)
    r = mcp_tools.run_tool("detect_duplicate", {"body": "레드블랙 트리 삭제할 때 이중 흑색 처리가 궁금합니다"})
    assert r["data"]["level"] == "low"


def test_rag_search_reports_evidence():
    fresh_db(index=True)
    r = mcp_tools.run_tool("rag_search", {"query": "양자 컴퓨터 큐비트 에러 정정 알고리즘"})
    assert r["ok"] and r["data"]["sufficient_evidence"] is False
    r = mcp_tools.run_tool("rag_search", {"query": "다익스트라 음수 간선"})
    assert r["data"]["sufficient_evidence"] is True and r["data"]["results"][0]["post_id"] == 6
    assert len(r["data"]["results"][0]["snippet"]) <= 300


def test_llm_tool_without_backend_is_execution_error():
    fresh_db(index=False)
    no_backend()
    r = mcp_tools.run_tool("suggest_tags", {"body": DRAFT})
    assert r["error_code"] == "EXECUTION_ERROR" and "LLMNotConfigured" in r["message"]
    assert not llm_client.is_configured()


def test_log_arguments_are_truncated():
    fresh_db(index=False)
    mcp_tools.run_tool("detect_duplicate", {"body": "가" * 3000})
    row = last_log()
    assert len(row["arguments_json"]) <= 500 and len(row["result_summary"]) <= 200
    assert isinstance(row["duration_ms"], int)
