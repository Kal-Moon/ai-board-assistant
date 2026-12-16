"""MCP tool executors for the Agent (real stdio ClientSession + in-process adapter)."""

from abc import ABC, abstractmethod
from contextlib import AsyncExitStack
import json
import os
from pathlib import Path
import sys
from typing import Any

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from app.agent.types import McpToolOutcome, McpToolSpec
from app.mcp.server import mcp as local_mcp_server

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _parse_mcp_call_result(result: Any) -> McpToolOutcome:
    """Normalize an MCP CallToolResult into McpToolOutcome."""
    is_error = bool(getattr(result, "is_error", False))
    structured = getattr(result, "structured_content", None)

    text_blocks = [
        block.text
        for block in (getattr(result, "content", None) or [])
        if hasattr(block, "text") and isinstance(block.text, str)
    ]
    raw_text = "\n".join(text_blocks).strip()

    if is_error:
        return McpToolOutcome(
            is_error=True,
            payload={"error": raw_text or "MCP Tool 실행 중 오류가 발생했습니다."},
            raw_text=raw_text or "MCP Tool 실행 중 오류가 발생했습니다.",
        )

    if structured is not None:
        return McpToolOutcome(
            is_error=False,
            payload=structured,
            raw_text=raw_text or json.dumps(structured, ensure_ascii=False),
        )

    if raw_text:
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            parsed = {"text": raw_text}
        return McpToolOutcome(is_error=False, payload=parsed, raw_text=raw_text)

    return McpToolOutcome(is_error=False, payload={}, raw_text="")


class McpToolExecutor(ABC):
    """Abstract async context manager for discovering and calling MCP tools."""

    async def __aenter__(self) -> "McpToolExecutor":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    @abstractmethod
    async def list_tools(self) -> list[McpToolSpec]:
        """Return available MCP tool specifications."""

    @abstractmethod
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolOutcome:
        """Invoke a named MCP tool with arguments."""


class StdioMcpToolExecutor(McpToolExecutor):
    """Connects to app.mcp.server over real MCP stdio JSON-RPC ClientSession."""

    def __init__(
        self,
        *,
        board_api_base_url: str | None = None,
        python_executable: str | None = None,
        cwd: Path | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.board_api_base_url = board_api_base_url
        self.python_executable = python_executable or sys.executable
        self.cwd = cwd or PROJECT_ROOT
        self.extra_env = extra_env or {}
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "StdioMcpToolExecutor":
        env = dict(os.environ)
        if self.board_api_base_url:
            env["BOARD_API_BASE_URL"] = self.board_api_base_url.rstrip("/")
        env.update(self.extra_env)

        params = StdioServerParameters(
            command=self.python_executable,
            args=["-m", "app.mcp.server"],
            cwd=str(self.cwd),
            env=env,
        )

        self._stack = AsyncExitStack()
        read_stream, write_stream = await self._stack.enter_async_context(
            stdio_client(params)
        )
        self._session = await self._stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self._session.initialize()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._session = None
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None

    async def list_tools(self) -> list[McpToolSpec]:
        if self._session is None:
            raise RuntimeError("StdioMcpToolExecutor session is not initialized.")
        result = await self._session.list_tools()
        return [
            McpToolSpec(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.input_schema or {"type": "object", "properties": {}}),
            )
            for tool in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolOutcome:
        if self._session is None:
            raise RuntimeError("StdioMcpToolExecutor session is not initialized.")
        result = await self._session.call_tool(name, arguments or {})
        return _parse_mcp_call_result(result)


class InProcessMcpToolExecutor(McpToolExecutor):
    """Calls the local FastMCP server instance in-process (used for isolated TestClient tests)."""

    def __init__(self, server: Any = local_mcp_server) -> None:
        self._server = server

    async def list_tools(self) -> list[McpToolSpec]:
        tools = await self._server.list_tools()
        return [
            McpToolSpec(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.input_schema or {"type": "object", "properties": {}}),
            )
            for tool in tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolOutcome:
        result = await self._server.call_tool(name, arguments or {})
        return _parse_mcp_call_result(result)
