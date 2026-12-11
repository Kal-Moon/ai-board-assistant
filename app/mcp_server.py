"""게시판 tool을 MCP로 노출하는 stdio 서버.

tool 목록, 입력 검증, 실행, 호출 로그는 모두 tools.py가 맡고, 이 파일은 MCP 요청을 registry에 전달만 한다.

실행:
    uv run python mcp_server.py
"""

import json

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

import db
from tools import call_tool, tool_definitions


def _call(name, arguments):
    # sqlite 연결은 만든 스레드에서만 쓸 수 있어서 호출마다 새로 연다.
    conn = db.connect()
    try:
        return call_tool(conn, name, arguments, caller="mcp")
    finally:
        conn.close()


async def list_tools(_context, _params):
    return types.ListToolsResult(
        tools=[
            types.Tool(name=tool["name"], description=tool["description"], input_schema=tool["parameters"])
            for tool in tool_definitions()
        ]
    )


async def handle_call_tool(_context, params):
    arguments = params.arguments if params.arguments is not None else {}
    result = await anyio.to_thread.run_sync(_call, params.name, arguments)
    text = json.dumps(result, ensure_ascii=False)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=not result["ok"])


server = Server(
    "ai-board-helper",
    version="0.1.0",
    instructions="학습 게시판의 게시글을 검색, 조회, 요약하고 글쓰기를 돕는 tool을 제공한다.",
    on_list_tools=list_tools,
    on_call_tool=handle_call_tool,
)


async def main():
    conn = db.connect()
    db.init_db(conn)
    conn.close()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
