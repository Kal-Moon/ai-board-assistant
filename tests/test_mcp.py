import asyncio
import os
from pathlib import Path
import sys

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from app.main import app
from app.mcp.client import BoardApiClient
from app.mcp.logging import read_mcp_tool_logs
from app.mcp.server import (
    ask_board_rag,
    generate_post_draft,
    get_post,
    list_posts,
    mcp,
    search_posts,
    set_api_client,
)
from app.seed import seed_database


class _TestClientBridgeTransport(httpx.BaseTransport):
    """Forward sync httpx requests to FastAPI's TestClient for isolated tests."""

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


@pytest.fixture()
def board_mcp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_mcp_board.db"
    log_file = tmp_path / "mcp_calls.jsonl"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("MCP_LOG_PATH", str(log_file))
    seed_database(db_path=db_file)

    with TestClient(app) as test_client:
        api_client = BoardApiClient(
            base_url="http://testserver",
            transport=_TestClientBridgeTransport(test_client),
        )
        set_api_client(api_client)
        try:
            yield test_client, db_file, log_file
        finally:
            set_api_client(None)


def test_list_posts_and_tag_filter(board_mcp_env):
    result = list_posts(limit=5)
    assert result["total_matched"] >= 30
    assert result["returned_count"] == 5
    assert len(result["posts"]) == 5

    filtered = list_posts(limit=10, tag="fastapi")
    assert filtered["tag_filter"] == "fastapi"
    assert filtered["returned_count"] >= 1
    assert all(
        any(tag.lower() == "fastapi" for tag in post["tags"])
        for post in filtered["posts"]
    )


def test_get_post_success_and_not_found_error(board_mcp_env):
    listing = list_posts(limit=1)
    first_id = listing["posts"][0]["id"]

    detail = get_post(post_id=first_id)
    assert detail["id"] == first_id
    assert "body" in detail
    assert isinstance(detail["comments"], list)

    with pytest.raises(ToolError, match="게시글을 찾을 수 없습니다"):
        get_post(post_id=999999)


@pytest.mark.parametrize("invalid_post_id", [0, -1, True])
def test_get_post_rejects_invalid_id(board_mcp_env, invalid_post_id):
    with pytest.raises(ToolError, match="post_id"):
        get_post(post_id=invalid_post_id)


@pytest.mark.parametrize("invalid_limit", [0, -5, 101, False])
def test_list_posts_rejects_invalid_limit(board_mcp_env, invalid_limit):
    with pytest.raises(ToolError, match="limit"):
        list_posts(limit=invalid_limit)


def test_search_posts_keyword_tag_and_validation(board_mcp_env):
    res = search_posts(query="프로세스 스레드 컨텍스트", top_k=3, mode="keyword")
    assert res["mode"] == "keyword"
    assert res["total_matched"] >= 1
    assert any("스레드" in post["title"] for post in res["posts"])

    tag_only = search_posts(tag="OS", top_k=10, mode="keyword")
    assert tag_only["tag_filter"] == "OS"
    assert tag_only["total_matched"] >= 1
    assert all(
        any(tag.lower() == "os" for tag in post["tags"])
        for post in tag_only["posts"]
    )

    with pytest.raises(ToolError, match="최소 하나"):
        search_posts()

    with pytest.raises(ToolError, match="days"):
        search_posts(days=0)

    with pytest.raises(ToolError, match="mode"):
        search_posts(query="스레드", mode="invalid")


def test_mcp_call_logging_records_success_and_errors(board_mcp_env):
    _, _, log_file = board_mcp_env

    list_posts(limit=2)
    with pytest.raises(ToolError):
        get_post(post_id=0)

    logs = read_mcp_tool_logs(log_path=log_file)
    assert len(logs) == 2
    assert logs[0]["tool_name"] == "list_posts"
    assert logs[0]["status"] == "ok"
    assert logs[0]["duration_ms"] >= 0
    assert logs[1]["tool_name"] == "get_post"
    assert logs[1]["status"] == "error"
    assert "post_id" in (logs[1]["error"] or "")


def test_ask_board_rag_success_and_validation(board_mcp_env, monkeypatch):
    def fake_ask_rag(question: str, top_k: int = 3, mode: str = "hybrid"):
        return {
            "answer": f"'{question}'에 대한 테스트 RAG 답변입니다.",
            "sources": [{"post_id": 1, "title": "샘플 글", "score": 0.91}],
            "grounded": True,
        }

    monkeypatch.setattr("app.main.ask_rag", fake_ask_rag)

    result = ask_board_rag(question="FastAPI CORS 설정은 어떻게 하나요?", top_k=2, mode="hybrid")
    assert result["grounded"] is True
    assert len(result["sources"]) == 1

    with pytest.raises(ToolError, match="question"):
        ask_board_rag(question="   ")

    with pytest.raises(ToolError, match="top_k"):
        ask_board_rag(question="질문", top_k=0)

    with pytest.raises(ToolError, match="mode"):
        ask_board_rag(question="질문", mode="keyword")


def test_generate_post_draft_uses_existing_tags_and_does_not_save(board_mcp_env):
    before_count = list_posts(limit=100)["total_matched"]

    draft = generate_post_draft(
        topic="FastAPI와 SQLite 연동 시 잠금 오류 해결",
        key_points=["WAL 모드 적용", "타임아웃 10초 설정"],
        post_type="troubleshooting",
    )

    assert draft["saved"] is False
    assert draft["title"] == "[트러블슈팅] FastAPI와 SQLite 연동 시 잠금 오류 해결"
    assert "## 1. 문제 상황" in draft["body_structure"]
    assert "WAL 모드 적용" in draft["body_structure"]
    assert "FastAPI" in draft["suggested_tags"]
    assert "SQLite" in draft["suggested_tags"]
    assert draft["reference_tag_count"] > 0

    after_count = list_posts(limit=100)["total_matched"]
    assert after_count == before_count


def test_generate_post_draft_validation(board_mcp_env):
    with pytest.raises(ToolError, match="topic"):
        generate_post_draft(topic="   ")

    with pytest.raises(ToolError, match="post_type"):
        generate_post_draft(topic="테스트", post_type="invalid")


def test_connection_and_timeout_errors_become_tool_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MCP_LOG_PATH", str(tmp_path / "err_mcp.jsonl"))

    def raise_connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    set_api_client(
        BoardApiClient(
            base_url="http://127.0.0.1:19999",
            transport=httpx.MockTransport(raise_connect_error),
        )
    )
    try:
        with pytest.raises(ToolError, match="연결할 수 없습니다"):
            list_posts()
    finally:
        set_api_client(None)

    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    set_api_client(
        BoardApiClient(
            base_url="http://127.0.0.1:19999",
            transport=httpx.MockTransport(raise_timeout),
        )
    )
    try:
        with pytest.raises(ToolError, match="응답 시간이 초과"):
            get_post(post_id=1)
    finally:
        set_api_client(None)


def test_mcp_server_registers_expected_tools():
    async def _list_tool_names() -> list[str]:
        tools = await mcp.list_tools()
        return sorted(tool.name for tool in tools)

    assert asyncio.run(_list_tool_names()) == [
        "ask_board_rag",
        "generate_post_draft",
        "get_post",
        "list_posts",
        "search_posts",
    ]


def test_mcp_stdio_protocol_returns_standard_is_error_on_invalid_post_id(tmp_path: Path):
    project_root = Path(__file__).resolve().parent.parent
    log_file = tmp_path / "stdio_mcp_calls.jsonl"

    async def _run_stdio_check():
        env = dict(os.environ)
        env["BOARD_API_BASE_URL"] = "http://127.0.0.1:19999"
        env["MCP_LOG_PATH"] = str(log_file)
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp.server"],
            cwd=str(project_root),
            env=env,
        )
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_result = await session.list_tools()
                tool_names = sorted(tool.name for tool in tools_result.tools)
                assert tool_names == [
                    "ask_board_rag",
                    "generate_post_draft",
                    "get_post",
                    "list_posts",
                    "search_posts",
                ]

                error_result = await session.call_tool("get_post", {"post_id": 0})
                assert error_result.is_error is True
                error_text = " ".join(
                    block.text
                    for block in error_result.content
                    if hasattr(block, "text")
                )
                assert "post_id" in error_text

    asyncio.run(_run_stdio_check())
    logs = read_mcp_tool_logs(log_path=log_file)
    assert len(logs) == 1
    assert logs[0]["tool_name"] == "get_post"
    assert logs[0]["status"] == "error"

