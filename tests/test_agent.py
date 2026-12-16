import asyncio
from pathlib import Path
import socket
import threading
import time
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.agent import (
    AgentContext,
    AgentModelClient,
    InProcessMcpToolExecutor,
    ModelFunctionCall,
    ModelTurn,
    StdioMcpToolExecutor,
    classify_request,
    read_agent_logs,
    run_agent,
    set_executor_factory,
)
from app.main import app
from app.mcp.client import BoardApiClient
from app.mcp.logging import read_mcp_tool_logs
from app.mcp.server import set_api_client
from app.seed import seed_database


class _TestClientBridgeTransport(httpx.BaseTransport):
    def __init__(self, test_client: TestClient) -> None:
        self._test_client = test_client

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.query:
            path = f"{path}?{request.url.query.decode()}"
        response = self._test_client.request(
            method=request.method,
            url=path,
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            content=response.content,
            request=request,
        )


class _ScriptedModelClient(AgentModelClient):
    """Deterministic fake LLM for testing Agent tool loop and guardrails."""

    def __init__(self, turns: list[ModelTurn]) -> None:
        self._turns = list(turns)
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        tool_specs,
        force_tool_call: bool = False,
    ) -> ModelTurn:
        self.calls.append(
            {
                "contents_len": len(contents),
                "has_tools": bool(tool_specs),
                "force_tool_call": force_tool_call,
            }
        )
        if not self._turns:
            return ModelTurn(text="최종 정리된 답변입니다.")
        return self._turns.pop(0)


@pytest.fixture()
def agent_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_agent_board.db"
    mcp_log = tmp_path / "mcp_calls.jsonl"
    agent_log = tmp_path / "agent_runs.jsonl"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("MCP_LOG_PATH", str(mcp_log))
    monkeypatch.setenv("AGENT_LOG_PATH", str(agent_log))
    seed_database(db_path=db_file)

    with TestClient(app) as test_client:
        api_client = BoardApiClient(
            base_url="http://testserver",
            transport=_TestClientBridgeTransport(test_client),
        )
        set_api_client(api_client)
        set_executor_factory(lambda _url: InProcessMcpToolExecutor())
        try:
            yield test_client, db_file, mcp_log, agent_log
        finally:
            set_executor_factory(None)
            set_api_client(None)


@pytest.mark.parametrize(
    ("message", "context", "expected"),
    [
        ("프로세스와 스레드 차이를 설명한 글을 찾아줘", None, "board_qa"),
        ("이 질문을 새 글로 올려도 될까?", None, "duplicate_check"),
        (
            "점검해줘",
            AgentContext(draft_title="프로세스 스레드 차이", draft_body="문맥 교환이 헷갈립니다."),
            "duplicate_check",
        ),
        ("제목과 태그를 추천해줘", None, "writing_assist"),
        ("2번 글 댓글 흐름을 정리해줘", None, "thread_summary"),
        ("이번 주 많이 나온 주제를 알려줘", None, "weekly_report"),
    ],
)
def test_classify_request_supports_all_5_types(message, context, expected):
    assert classify_request(message, context) == expected


def test_agent_integration_scenario_duplicate_check_workflow(agent_env):
    _, _, mcp_log, agent_log = agent_env

    fake_llm = _ScriptedModelClient(
        [
            ModelTurn(
                function_calls=[
                    ModelFunctionCall(
                        name="search_posts",
                        args={
                            "query": "프로세스 스레드 컨텍스트 스위칭",
                            "top_k": 3,
                            "mode": "keyword",
                        },
                    )
                ]
            ),
            ModelTurn(
                function_calls=[
                    ModelFunctionCall(name="get_post", args={"post_id": 2}),
                ]
            ),
            ModelTurn(
                function_calls=[
                    ModelFunctionCall(
                        name="generate_post_draft",
                        args={
                            "topic": "프로세스와 스레드 컨텍스트 스위칭 비용 질문",
                            "key_points": ["TLB 플러시", "CR3 교체"],
                            "post_type": "question",
                        },
                    )
                ]
            ),
            ModelTurn(
                text=(
                    "중복 가능성이 있습니다. [게시글 #2: 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교]를 "
                    "먼저 확인하시고, 추가 질문은 댓글로 남기거나 개선 제목으로 새 글을 작성해 보세요."
                )
            ),
        ]
    )

    result = asyncio.run(
        run_agent(
            "이 질문을 게시판에 올려도 될까요?",
            context=AgentContext(
                draft_title="프로세스와 스레드 문맥 교환 비용 질문",
                draft_body="프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.",
                requested_type="duplicate_check",
            ),
            executor=InProcessMcpToolExecutor(),
            model_client=fake_llm,
            log_path=agent_log,
        )
    )

    assert result["request_type"] == "duplicate_check"
    assert result["used_tools"] == ["search_posts", "get_post", "generate_post_draft"]
    assert result["had_tool_error"] is False
    assert result["draft_check"] is not None
    assert len(result["draft_check"]["related_posts"]) >= 1
    assert result["draft_check"]["suggested_title"].startswith("[질문]")
    assert len(result["draft_check"]["suggested_tags"]) >= 1
    assert any(src["post_id"] == 2 for src in result["sources"])

    # Verify both Agent and MCP JSONL logs were persisted
    agent_logs = read_agent_logs(log_path=agent_log)
    mcp_logs = read_mcp_tool_logs(log_path=mcp_log)
    assert len(agent_logs) == 1
    assert agent_logs[0]["log_id"] == result["log_id"]
    assert agent_logs[0]["used_tools"] == ["search_posts", "get_post", "generate_post_draft"]
    assert len(mcp_logs) == 3


def test_agent_prevents_infinite_duplicate_tool_loop(agent_env):
    _, _, mcp_log, agent_log = agent_env

    fake_llm = _ScriptedModelClient(
        [
            ModelTurn(function_calls=[ModelFunctionCall(name="get_post", args={"post_id": 1})]),
            ModelTurn(function_calls=[ModelFunctionCall(name="get_post", args={"post_id": 1})]),
            ModelTurn(function_calls=[ModelFunctionCall(name="get_post", args={"post_id": 1})]),
            ModelTurn(text="1번 게시글 요약입니다."),
        ]
    )

    result = asyncio.run(
        run_agent(
            "1번 글 요약해줘",
            context=AgentContext(post_id=1, requested_type="thread_summary"),
            max_steps=5,
            executor=InProcessMcpToolExecutor(),
            model_client=fake_llm,
            log_path=agent_log,
        )
    )

    statuses = [t["status"] for t in result["tool_calls"]]
    assert statuses[0] == "ok"
    assert "blocked_duplicate" in statuses
    # MCP server must only have been called once for get_post(1)
    assert len(read_mcp_tool_logs(log_path=mcp_log)) == 1
    assert result["answer"]


def test_agent_enforces_max_steps_and_synthesizes_final_answer(agent_env):
    _, _, _, agent_log = agent_env

    fake_llm = _ScriptedModelClient(
        [
            ModelTurn(function_calls=[ModelFunctionCall(name="list_posts", args={"limit": 3})]),
            ModelTurn(function_calls=[ModelFunctionCall(name="get_post", args={"post_id": 1})]),
            ModelTurn(text="최대 단계 도달 후 최종 정리 답변입니다."),
        ]
    )

    result = asyncio.run(
        run_agent(
            "이번 주 인기 주제를 정리해줘",
            max_steps=2,
            executor=InProcessMcpToolExecutor(),
            model_client=fake_llm,
            log_path=agent_log,
        )
    )

    assert result["steps_taken"] == 2
    assert result["max_steps"] == 2
    assert len(result["tool_calls"]) == 2
    assert "최종 정리" in result["answer"]


def test_agent_reflects_tool_failure_in_final_answer(agent_env):
    _, _, _, agent_log = agent_env

    fake_llm = _ScriptedModelClient(
        [
            ModelTurn(
                function_calls=[ModelFunctionCall(name="get_post", args={"post_id": 999999})]
            ),
            # Deliberately omit failure wording to verify guardrail appends error notice
            ModelTurn(text="요청하신 작업 결과를 정리했습니다."),
        ]
    )

    result = asyncio.run(
        run_agent(
            "999999번 글 요약해줘",
            context=AgentContext(post_id=999999, requested_type="thread_summary"),
            executor=InProcessMcpToolExecutor(),
            model_client=fake_llm,
            log_path=agent_log,
        )
    )

    assert result["had_tool_error"] is True
    assert result["tool_calls"][0]["status"] == "error"
    assert "게시글을 찾을 수 없습니다" in result["answer"]


def test_agent_enforces_minimum_one_tool_call(agent_env):
    _, _, mcp_log, agent_log = agent_env

    fake_llm = _ScriptedModelClient(
        [
            # Model tries to skip tools on turn 1
            ModelTurn(text="도구 없이 대답해 보겠습니다."),
            ModelTurn(text="최근 게시글 기준 주간 리포트입니다."),
        ]
    )

    result = asyncio.run(
        run_agent(
            "이번 주 주간 리포트를 만들어줘",
            executor=InProcessMcpToolExecutor(),
            model_client=fake_llm,
            log_path=agent_log,
        )
    )

    assert len(result["used_tools"]) >= 1
    assert "list_posts" in result["used_tools"]
    assert len(read_mcp_tool_logs(log_path=mcp_log)) >= 1


def test_api_agent_run_validation_and_response(agent_env, monkeypatch):
    test_client, _, _, _ = agent_env

    bad_res = test_client.post("/api/agent/run", json={"message": "   "})
    assert bad_res.status_code == 422

    fake_llm = _ScriptedModelClient(
        [
            ModelTurn(function_calls=[ModelFunctionCall(name="list_posts", args={"limit": 5})]),
            ModelTurn(text="최근 OS와 RAG 주제가 가장 많았습니다."),
        ]
    )
    monkeypatch.setattr("app.agent.runner.GeminiModelClient", lambda *a, **kw: fake_llm)

    res = test_client.post(
        "/api/agent/run",
        json={"message": "이번 주 많이 나온 주제를 알려줘"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["request_type"] == "weekly_report"
    assert data["used_tools"] == ["list_posts"]
    assert "OS" in data["answer"]


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_agent_end_to_end_real_stdio_mcp_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Spin up a real uvicorn server and verify Agent -> stdio MCP subprocess -> FastAPI HTTP."""
    db_file = tmp_path / "stdio_e2e.db"
    mcp_log = tmp_path / "stdio_mcp_e2e.jsonl"
    agent_log = tmp_path / "stdio_agent_e2e.jsonl"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("MCP_LOG_PATH", str(mcp_log))
    monkeypatch.setenv("AGENT_LOG_PATH", str(agent_log))
    seed_database(db_path=db_file)

    port = _get_free_port()
    base_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        # Wait until live HTTP server accepts requests
        for _ in range(50):
            try:
                resp = httpx.get(f"{base_url}/api/posts", timeout=1.0)
                if resp.status_code == 200:
                    break
            except httpx.RequestError:
                time.sleep(0.1)
        else:
            pytest.fail("Live test uvicorn server failed to start")

        fake_llm = _ScriptedModelClient(
            [
                ModelTurn(
                    function_calls=[
                        ModelFunctionCall(
                            name="search_posts",
                            args={"query": "컨텍스트 스위칭", "top_k": 3, "mode": "keyword"},
                        )
                    ]
                ),
                ModelTurn(
                    function_calls=[
                        ModelFunctionCall(name="get_post", args={"post_id": 2}),
                        ModelFunctionCall(
                            name="generate_post_draft",
                            args={"topic": "컨텍스트 스위칭 비용 정리", "post_type": "question"},
                        ),
                    ]
                ),
                ModelTurn(text="실제 stdio MCP 세션을 통해 점검을 완료했습니다."),
            ]
        )

        result = asyncio.run(
            run_agent(
                "이 질문을 올려도 될까요?",
                context=AgentContext(
                    draft_title="컨텍스트 스위칭 비용",
                    draft_body="프로세스와 스레드 문맥 교환 차이가 궁금합니다.",
                    requested_type="duplicate_check",
                ),
                executor=StdioMcpToolExecutor(
                    board_api_base_url=base_url,
                    extra_env={"MCP_LOG_PATH": str(mcp_log)},
                ),
                model_client=fake_llm,
                log_path=agent_log,
            )
        )

        assert result["used_tools"] == ["search_posts", "get_post", "generate_post_draft"]
        assert result["had_tool_error"] is False
        assert any(p["post_id"] == 2 for p in result["draft_check"]["related_posts"])

        mcp_logs = read_mcp_tool_logs(log_path=mcp_log)
        assert [entry["tool_name"] for entry in mcp_logs] == [
            "search_posts",
            "get_post",
            "generate_post_draft",
        ]
        assert all(entry["status"] == "ok" for entry in mcp_logs)
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_draft_check_tiers_exact_copy_paraphrased_and_brand_new():
    from app.agent.runner import _build_draft_check
    from app.agent.types import McpToolOutcome

    # Case A: Exact copy of #26 among 5 search_posts hits -> only #26 in related_posts/strong_matches
    exact_hits = [
        {"post_id": 26, "title": "Agent 구현 시 무한 루프 방지와 최대 반복 횟수 제한 설계", "score": 0.0328, "vector_score": 0.8735, "tags": ["AI", "MCP", "Agent"], "comment_count": 1},
        {"post_id": 25, "title": "MCP Tool 입력값 검증과 일관된 오류 응답 포맷 설계", "score": 0.032, "vector_score": 0.7192, "tags": ["AI", "MCP", "예외처리", "로깅"], "comment_count": 1},
        {"post_id": 12, "title": "이분 탐색(Binary Search) 경계 조건 무한 루프 안 빠지는 팁", "score": 0.0299, "vector_score": 0.5719, "tags": ["알고리즘", "이분탐색"], "comment_count": 1},
    ]
    res_exact = _build_draft_check(
        "duplicate_check",
        [
            ("search_posts", McpToolOutcome(is_error=False, payload={"posts": exact_hits}, raw_text="")),
            ("generate_post_draft", McpToolOutcome(is_error=False, payload={"title": "[질문] Agent 구현 시 무한 루프 방지와 최대 반복 횟수 제한 설계", "suggested_tags": ["AI", "MCP", "Agent", "예외처리", "로깅"]}, raw_text="")),
        ],
        AgentContext(draft_title="Agent 구현 시 무한 루프 방지와 최대 반복 횟수 제한 설계"),
    )
    assert res_exact is not None
    assert res_exact["duplicate_risk"] == "high"
    assert [p["post_id"] for p in res_exact["related_posts"]] == [26]
    assert [p["post_id"] for p in res_exact["strong_matches"]] == [26]
    assert [p["post_id"] for p in res_exact["reference_posts"]] == [25, 12]
    assert res_exact["suggested_tags"] == ["AI", "MCP", "Agent"]

    # Case B: Paraphrased question -> keeps both close strong hits (#2, #1), separates weaker hits (#3, #5)
    para_hits = [
        {"post_id": 2, "title": "멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교", "score": 0.0328, "vector_score": 0.8011, "tags": ["OS", "프로세스", "스레드", "컨텍스트스위칭"], "comment_count": 2},
        {"post_id": 1, "title": "프로세스와 스레드의 핵심 차이가 헷갈립니다", "score": 0.0323, "vector_score": 0.7215, "tags": ["OS", "프로세스", "스레드", "CS"], "comment_count": 2},
        {"post_id": 3, "title": "멀티스레드 환경에서 Race Condition과 Mutex 사용법 정리", "score": 0.0313, "vector_score": 0.6578, "tags": ["OS", "스레드", "동기화"], "comment_count": 1},
    ]
    res_para = _build_draft_check(
        "duplicate_check",
        [("search_posts", McpToolOutcome(is_error=False, payload={"posts": para_hits}, raw_text=""))],
        AgentContext(draft_title="프로세스와 스레드 문맥 교환 비용 질문"),
    )
    assert res_para is not None
    assert res_para["duplicate_risk"] == "high"
    assert [p["post_id"] for p in res_para["related_posts"]] == [2, 1]
    assert [p["post_id"] for p in res_para["reference_posts"]] == [3]

    # Case C: Brand-new topic where FTS5 matched generic words with low vector_score (< 0.65)
    weak_hits = [
        {"post_id": 26, "title": "Agent 구현 시 무한 루프 방지와 최대 반복 횟수 제한 설계", "score": 0.0323, "vector_score": 0.6039, "tags": ["AI", "MCP", "Agent"], "comment_count": 1},
    ]
    res_new = _build_draft_check(
        "duplicate_check",
        [("search_posts", McpToolOutcome(is_error=False, payload={"posts": weak_hits}, raw_text=""))],
        AgentContext(draft_title="Redis 캐시 스탬피드 방지 전략 질문"),
    )
    assert res_new is not None
    assert res_new["duplicate_risk"] == "low"
    assert res_new["recommendation"] == "create_new_post"
    assert res_new["related_posts"] == []
    assert [p["post_id"] for p in res_new["reference_posts"]] == [26]

