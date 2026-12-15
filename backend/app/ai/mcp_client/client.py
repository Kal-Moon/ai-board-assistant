"""D4: mcp_server 에 접속해서 도구 목록을 받아오고, 도구를 호출한다.

- list_tools()           → agent/tools.py 의 TOOLS 와 같은 형식 [{name, description, parameters}]
- call_tool(name, args)  → agent/tools.py 의 run_tool 과 같은 형식 (JSON 문자열, 오류면 {"error", "message"})
  → runner 는 로컬 도구인지 MCP 도구인지 구분할 필요가 없다

MCP SDK 는 async 전용이고 Flask 는 sync 라서, 호출마다 asyncio.run 으로 감싼다.
(호출마다 연결 → initialize → 요청 → 종료. 단순한 대신 매번 왕복이 조금 더 듦)
접속 주소: current_app.config["MCP_SERVER_URL"]
"""
import asyncio
import json
import logging

from flask import current_app
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)


# ---------- 공개 함수 (sync) ----------

def list_tools() -> list[dict]:
    """MCP 서버의 도구 목록을 TOOLS 형식으로.
    서버에 못 붙으면 예외를 그대로 던진다 → 쓰는 쪽(agent)에서 로컬 도구로 대체할지 정함
    """
    return asyncio.run(_list_tools(_url()))


def call_tool(name: str, args: dict) -> str:
    """MCP 서버에 도구 실행 요청. run_tool 처럼 예외를 던지지 않고 항상 JSON 문자열을 돌려준다"""
    try:
        return asyncio.run(_call_tool(_url(), name, args or {}))
    except Exception:
        # 연결 실패, 타임아웃 등 → 원인은 로그에, LLM 에게는 짧게
        logger.exception("MCP 도구 호출 실패: tool=%s args=%s", name, args)
        return _error("MCP_UNAVAILABLE", f"{name} 실행 중 MCP 서버에 연결하지 못했습니다.")


# ---------- 실제 통신 (async) ----------

async def _list_tools(url: str) -> list[dict]:
    async with streamable_http_client(url) as (read, write, _):  # 세 번째는 세션 id 콜백 (안 씀)
        async with ClientSession(read, write) as session:
            await session.initialize()  # initialize 요청 → 응답 → initialized 알림 (프로토콜 핸드셰이크)
            result = await session.list_tools()

    # MCP 의 inputSchema 가 곧 TOOLS 의 parameters (둘 다 JSON Schema)
    return [
        {"name": t.name, "description": t.description or "", "parameters": t.inputSchema}
        for t in result.tools
    ]


async def _call_tool(url: str, name: str, args: dict) -> str:
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)

    # content 는 [TextContent, ImageContent, ...] 배열. 우리 서버는 텍스트만 쓰므로 text 만 모은다
    text = "\n".join(c.text for c in result.content if c.type == "text")

    if result.isError:  # 도구 실행 오류 (검증 실패, 404, Flask 꺼짐 등) → run_tool 과 같은 오류 형식으로
        return _error("MCP_TOOL_ERROR", text or f"{name} 실행 중 오류가 발생했습니다.")

    # 반환값이 list 면 structuredContent 가 {"result": [...]} 로 감싸져 옴 → 로컬 도구와 같은 모양으로 풀기
    if result.structuredContent is not None:
        data = result.structuredContent
        if isinstance(data, dict) and set(data) == {"result"}:
            data = data["result"]
        return json.dumps(data, ensure_ascii=False)

    # dict 반환(get_post)은 structuredContent 없이 들여쓰기된 JSON 텍스트로 옴 → 한 줄 JSON 으로 맞춤 (토큰 절약)
    try:
        return json.dumps(json.loads(text), ensure_ascii=False)
    except ValueError:  # JSON 이 아닌 그냥 텍스트면 그대로
        return text


# ---------- 도우미 ----------

def _url() -> str:
    return current_app.config["MCP_SERVER_URL"]


def _error(code: str, message: str) -> str:
    """agent/tools.py 의 _error 와 같은 형식"""
    return json.dumps({"error": code, "message": message}, ensure_ascii=False)
