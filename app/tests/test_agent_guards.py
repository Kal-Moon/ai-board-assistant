import json

import pytest

import config
import agent
from agent import AgentInputError, run_agent
from llm import LLMError, LLMReply, ToolCall
from llm import fake

DRAFT = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다."


def classify_as(intent):
    return json.dumps({"intent": intent, "reason": "테스트용 분류"})


def tool_calls(*calls):
    return LLMReply(
        tool_calls=[ToolCall(id=f"call-{index}", name=name, args=args) for index, (name, args) in enumerate(calls)]
    )


def final(**fields):
    return json.dumps({"answer": "최종 답변입니다.", **fields})


def kinds(response):
    return [step["kind"] for step in response["steps"]]


def logged_tools(conn):
    return [row["tool"] for row in conn.execute("SELECT tool FROM tool_logs ORDER BY id")]


def test_duplicate_check_scenario(board, conn):
    fake.push(
        classify_as("duplicate_check"),
        tool_calls(("detect_duplicate", {"body": DRAFT})),
        tool_calls(("get_post", {"post_id": board["thread"]})),
        tool_calls(("suggest_tags", {"body": DRAFT})),
        json.dumps({"tags": ["OS", "thread"]}),  # suggest_tags 안에서 쓰는 응답
        "확인을 마쳤습니다.",
        final(
            duplicate_risk="high",
            recommendation="comment_on_existing",
            related_post_ids=[board["thread"], 9999],
            improved_title="프로세스와 스레드의 문맥 교환 비용 차이",
            suggested_tags=["지어낸태그"],
        ),
    )

    response = run_agent(conn, "이 질문을 게시판에 올려도 될까요?", {"draft_title": "", "draft_body": DRAFT})

    assert response["intent"] == "duplicate_check"
    assert response["status"] == "done"
    assert response["answer"] == "최종 답변입니다."
    assert response["tools_used"] == ["detect_duplicate", "get_post", "suggest_tags"]
    assert response["failures"] == []
    assert response["model"] == "fake-chat"
    assert kinds(response) == ["classify", "tool_call", "tool_call", "tool_call", "final"]

    result = response["result"]
    assert result["duplicate_risk"] == "high"
    assert result["recommendation"] == "comment_on_existing"
    assert [post["post_id"] for post in result["related_posts"]] == [board["thread"]]
    assert result["related_posts"][0]["title"] == "프로세스와 스레드의 차이가 궁금합니다"
    assert result["improved_title"] == "프로세스와 스레드의 문맥 교환 비용 차이"
    assert result["suggested_tags"] == ["OS", "thread"]

    assert fake.calls[1]["tools"] and [tool["name"] for tool in fake.calls[1]["tools"]] == [
        "detect_duplicate",
        "get_post",
        "suggest_tags",
    ]
    assert DRAFT in fake.calls[1]["messages"][1]["content"]


def test_run_is_saved_with_steps(board, conn):
    fake.push(classify_as("qa"), tool_calls(("rag_search", {"query": "스레드"})), "찾았습니다.", final())

    response = run_agent(conn, "스레드 글 찾아줘")
    record = agent.get_run(conn, response["run_id"])

    assert record["request"] == "스레드 글 찾아줘"
    assert record["intent"] == "qa"
    assert record["status"] == "done"
    assert record["chat_model"] == "fake-chat"
    assert record["embedding_model"] == "fake-embed"
    assert record["finished_at"]
    assert record["final"]["answer"] == "최종 답변입니다."
    assert [step["kind"] for step in record["steps"]] == ["classify", "tool_call", "final"]
    assert record["steps"][1]["tool"] == "rag_search"
    assert record["steps"][1]["args"] == {"query": "스레드"}
    assert record["steps"][1]["ok"] is True
    assert record["steps"][1]["result"]["data"]["results"]

    log = conn.execute("SELECT caller, run_id FROM tool_logs").fetchone()
    assert (log["caller"], log["run_id"]) == ("agent", response["run_id"])


def test_stops_at_max_steps(board, conn, monkeypatch):
    monkeypatch.setattr(config, "AGENT_MAX_STEPS", 3)
    queries = iter(["스레드", "프로세스", "문맥 교환", "TLB", "PCB"])
    keep_searching = lambda messages, tools, json_mode: tool_calls(("rag_search", {"query": next(queries)}))
    fake.push(classify_as("qa"), keep_searching, keep_searching, keep_searching, final())

    response = run_agent(conn, "스레드 글 찾아줘")

    assert response["status"] == "max_steps"
    assert kinds(response) == ["classify", "tool_call", "tool_call", "tool_call", "final"]
    assert len(fake.calls) == 5  # 분류 1 + 반복 3 + 최종 답변 1
    assert response["answer"] == "최종 답변입니다."


def test_same_call_is_blocked_and_loop_ends(board, conn):
    same = tool_calls(("rag_search", {"query": "스레드"}))
    fake.push(classify_as("qa"), same, same, same, final())

    response = run_agent(conn, "스레드 글 찾아줘")

    assert response["answer"] == "최종 답변입니다."
    assert kinds(response) == ["classify", "tool_call", "blocked", "blocked", "final"]
    assert "이미 호출" in response["steps"][2]["reason"]
    assert logged_tools(conn) == ["rag_search"]
    assert response["tools_used"] == ["rag_search"]
    assert response["failures"] == []
    assert response["status"] == "done"
    assert len(fake.calls) == 5  # 분류 1 + 반복 3 + 최종 답변 1


def test_same_call_with_reordered_arguments_is_blocked(board, conn):
    fake.push(
        classify_as("qa"),
        tool_calls(("rag_search", {"query": "스레드", "top_k": 3})),
        tool_calls(("rag_search", {"top_k": 3, "query": "스레드"})),
        "끝",
        final(),
    )

    response = run_agent(conn, "스레드 글 찾아줘")

    assert kinds(response) == ["classify", "tool_call", "blocked", "final"]


def test_each_tool_has_a_call_limit(board, conn):
    fake.push(
        classify_as("qa"),
        tool_calls(*[("get_post", {"post_id": post_id}) for post_id in (1, 2, 3, 4)]),
        "끝",
        final(),
    )

    response = run_agent(conn, "글을 전부 읽어줘")

    assert kinds(response) == ["classify", "tool_call", "tool_call", "tool_call", "blocked", "final"]
    assert "최대 3번" in response["steps"][4]["reason"]
    assert logged_tools(conn) == ["get_post"] * 3


def test_tool_failure_is_reported_in_answer(board, conn):
    fake.push(
        classify_as("comment_summary"),
        tool_calls(("summarize_thread", {"post_id": 999})),
        "게시글을 찾지 못했습니다.",
        final(answer="요청한 게시글을 요약하지 못했습니다."),
    )

    response = run_agent(conn, "이 게시글 댓글 흐름을 정리해줘", {"post_id": 999})

    assert response["tools_used"] == []
    assert response["failures"] == [
        {"tool": "summarize_thread", "code": "NOT_FOUND", "message": "게시글 999을(를) 찾을 수 없습니다."}
    ]
    assert response["answer"].startswith("요청한 게시글을 요약하지 못했습니다.")
    assert "summarize_thread (NOT_FOUND: 게시글 999을(를) 찾을 수 없습니다.)" in response["answer"]
    assert response["steps"][1]["ok"] is False
    assert response["result"]["post_id"] is None

    final_prompt = fake.calls[-1]["messages"][1]["content"]
    assert "실패: NOT_FOUND" in final_prompt


def test_summary_of_other_post_is_not_shown_for_missing_target(board, conn):
    # 대상 글이 없을 때 모델이 다른 글을 찾아 요약해도 result에 그 글을 넣지 않는다.
    fake.push(
        classify_as("comment_summary"),
        tool_calls(("summarize_thread", {"post_id": 999})),
        tool_calls(("summarize_thread", {"post_id": board["thread"]})),
        json.dumps({"summary": "다른 글 요약.", "key_points": ["다른 글"]}),
        "끝",
        final(answer="요청한 게시글을 찾지 못했습니다.", post_id=board["thread"], summary="다른 글 요약."),
    )

    response = run_agent(conn, "이 게시글 댓글 흐름을 정리해줘", {"post_id": 999})

    result = response["result"]
    assert result["post_id"] is None
    assert result["title"] is None
    assert result["summary"] == ""


def test_failed_then_successful_call(board, conn):
    fake.push(
        classify_as("comment_summary"),
        tool_calls(("summarize_thread", {"post_id": "abc"})),
        tool_calls(("summarize_thread", {"post_id": board["thread"]})),
        json.dumps({"summary": "TLB 때문이라는 결론.", "key_points": ["TLB"]}),
        "끝",
        final(post_id=board["thread"]),
    )

    response = run_agent(conn, "댓글 정리해줘", {"post_id": board["thread"]})

    assert response["tools_used"] == ["summarize_thread"]
    assert [failure["code"] for failure in response["failures"]] == ["INVALID_INPUT"]
    assert response["result"]["summary"] == "TLB 때문이라는 결론."
    assert response["result"]["post_id"] == board["thread"]
    assert response["result"]["comment_count"] == 2


def test_default_tool_runs_when_model_never_calls_one(board, conn):
    fake.push(classify_as("qa"), "tool 없이 답합니다.", "그래도 tool 없이 답합니다.", "검색 결과를 봤습니다.", final())

    response = run_agent(conn, "프로세스와 스레드 차이를 설명한 글을 찾아줘")

    assert kinds(response) == ["classify", "nudge", "tool_call", "final"]
    assert response["steps"][2]["tool"] == "rag_search"
    assert response["steps"][2]["forced"] is True
    assert response["tools_used"] == ["rag_search"]
    assert response["result"]["related_posts"][0]["post_id"] == board["thread"]

    nudge = fake.calls[2]["messages"][-1]
    assert nudge["role"] == "user" and "tool" in nudge["content"]
    forced_result = fake.calls[3]["messages"][-1]
    assert forced_result["role"] == "tool" and forced_result["tool_call_id"] == "forced-1"


def test_default_tool_runs_even_when_steps_run_out(board, conn, monkeypatch):
    monkeypatch.setattr(config, "AGENT_MAX_STEPS", 1)
    fake.push(classify_as("duplicate_check"), "tool 없이 답합니다.", final())

    response = run_agent(conn, "올려도 될까요?", {"draft_body": DRAFT})

    assert response["status"] == "max_steps"
    assert response["tools_used"] == ["detect_duplicate"]
    assert response["result"]["related_posts"][0]["post_id"] == board["thread"]
    assert response["result"]["duplicate_risk"] in ("high", "medium", "low")


def test_unclassifiable_request_falls_back_to_qa(board, conn):
    fake.push("분류할 수 없습니다", tool_calls(("rag_search", {"query": "스레드"})), "끝", final())

    response = run_agent(conn, "스레드")

    assert response["intent"] == "qa"
    assert "기본 유형" in response["steps"][0]["reason"]


def test_tool_outside_intent_is_not_executed(board, conn):
    fake.push(classify_as("qa"), tool_calls(("create_post_draft", {"topic": "스레드 질문 초안"})), "끝", final())

    response = run_agent(conn, "스레드 글 찾아줘")

    assert response["failures"][0]["code"] == "NOT_ALLOWED"
    assert response["tools_used"] == []
    assert logged_tools(conn) == []


def test_unparseable_arguments_are_reported(board, conn):
    fake.push(classify_as("qa"), tool_calls(("get_post", None)), "끝", final())

    response = run_agent(conn, "글 읽어줘")

    assert response["failures"][0]["code"] == "INVALID_INPUT"


def test_answer_falls_back_when_final_reply_is_not_json(board, conn):
    fake.push(
        classify_as("duplicate_check"),
        tool_calls(("detect_duplicate", {"body": DRAFT})),
        "비슷한 글이 있습니다.",
        "JSON이 아닌 최종 답변",
        "다시 JSON이 아닌 최종 답변",
    )

    response = run_agent(conn, "올려도 될까요?", {"draft_title": "문맥 교환 질문", "draft_body": DRAFT})

    assert response["answer"] == "다시 JSON이 아닌 최종 답변"
    result = response["result"]
    assert result["duplicate_risk"] in ("high", "medium", "low")
    assert result["recommendation"] in ("new_post", "comment_on_existing")
    assert result["related_posts"][0]["post_id"] == board["thread"]
    assert result["improved_title"] == "문맥 교환 질문"
    assert result["suggested_tags"] == []


def test_empty_related_list_from_model_is_respected(board, conn):
    fake.push(classify_as("qa"), tool_calls(("rag_search", {"query": "스레드"})), "끝", final(related_post_ids=[]))

    response = run_agent(conn, "스레드 글 찾아줘")

    assert response["result"]["related_posts"] == []


def test_weekly_report_counts_tags_in_code(board, conn):
    fake.push(
        classify_as("weekly_report"),
        tool_calls(("search_posts", {"date_from": "2026-12-07", "date_to": "2026-12-10", "limit": 20})),
        "끝",
        final(highlights=[{"post_id": board["tcp"]}, {"post_id": 9999}]),
    )

    response = run_agent(conn, "이번 주 많이 나온 주제를 알려줘")

    result = response["result"]
    assert result["period"] == "2026-12-07 ~ 2026-12-10"
    assert result["post_count"] == 2
    assert {"tag": "OS", "count": 1} in result["top_tags"]
    assert result["highlights"] == [{"post_id": board["tcp"], "title": "TCP 3-way handshake 순서 질문"}]
    assert "[집계]" in fake.calls[-1]["messages"][1]["content"]


def test_moderation_flags_only_real_comments(board, conn):
    comment_id = conn.execute("SELECT id FROM comments ORDER BY id LIMIT 1").fetchone()["id"]
    fake.push(
        classify_as("moderation"),
        tool_calls(("get_post", {"post_id": board["thread"]})),
        "끝",
        final(
            flagged=[
                {"post_id": board["thread"], "comment_id": comment_id, "reason": "어조가 공격적입니다."},
                {"post_id": board["thread"], "comment_id": 9999, "reason": "없는 댓글"},
            ]
        ),
    )

    response = run_agent(conn, "논쟁이 심한 댓글이 있는지 봐줘", {"post_id": board["thread"]})

    assert response["result"]["checked_post_ids"] == [board["thread"]]
    assert response["result"]["flagged"] == [
        {
            "post_id": board["thread"],
            "comment_id": comment_id,
            "author": "mentor01",
            "excerpt": "스레드는 주소 공간을 공유해서 TLB를 비우지 않습니다.",
            "reason": "어조가 공격적입니다.",
        }
    ]


@pytest.mark.parametrize(
    "message, context",
    [
        ("", None),
        ("   ", None),
        (None, None),
        ("가" * 2001, None),
        ("질문", "문자열"),
        ("질문", {"post_id": "3"}),
        ("질문", {"post_id": 0}),
        ("질문", {"draft_body": 123}),
    ],
)
def test_invalid_input_is_rejected_before_any_llm_call(conn, message, context):
    with pytest.raises(AgentInputError):
        run_agent(conn, message, context)
    assert fake.calls == []
    assert conn.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0] == 0


def test_llm_failure_marks_run_as_error(board, conn):
    fake.push(classify_as("qa"), LLMError("API 연결 실패"))

    with pytest.raises(LLMError):
        run_agent(conn, "스레드 글 찾아줘")

    run = conn.execute("SELECT status, intent, final_json FROM agent_runs").fetchone()
    assert run["status"] == "error"
    assert run["intent"] == "qa"
    assert "API 연결 실패" in run["final_json"]


def test_agent_api(client, board):
    fake.push(classify_as("qa"), tool_calls(("rag_search", {"query": "스레드"})), "끝", final())

    response = client.post("/api/agent/run", json={"message": "스레드 글 찾아줘"})

    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == {"run_id", "intent", "status", "answer", "result", "tools_used", "failures", "steps", "model"}

    record = client.get(f"/api/agent/runs/{data['run_id']}")
    assert record.status_code == 200
    assert record.get_json()["final"]["tools_used"] == ["rag_search"]


def test_agent_api_errors(client, board):
    invalid = client.post("/api/agent/run", json={"message": ""})
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "INVALID_INPUT"

    missing = client.get("/api/agent/runs/999")
    assert missing.status_code == 404

    fake.push(LLMError("API 연결 실패"))
    failed = client.post("/api/agent/run", json={"message": "스레드 글 찾아줘"})
    assert failed.status_code == 502
    assert failed.get_json()["error"] == {"code": "LLM_ERROR", "message": "API 연결 실패"}
