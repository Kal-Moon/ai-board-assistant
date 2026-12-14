"""MCP 서버 (stdio). Claude 등 MCP 클라이언트에 연결하거나 `python app/tests/mcp_client.py`로 확인.

tool의 설명, 입력 형식, 본체는 mcp_tools.py에 있고 여기서는 MCP 규격으로 노출만 한다.
그래서 Agent와 외부 AI 앱이 같은 설명을 보고, 검증과 로그도 call_tool()에서 공통 처리된다.
"""
import json

import anyio
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool, ToolAnnotations

import db
import mcp_tools


async def list_tools(_ctx, _params):
    return ListToolsResult(tools=[
        Tool(name=t["name"], description=t["description"], inputSchema=t["input_schema"],
             annotations=ToolAnnotations(readOnlyHint=True))  # 글과 댓글을 바꾸는 tool은 없다
        for t in mcp_tools.tool_defs()])


async def call_tool(_ctx, params):
    args = {k: v for k, v in (params.arguments or {}).items() if v is not None}
    out = await anyio.to_thread.run_sync(mcp_tools.call_tool, params.name, args)  # DB와 API를 기다리는 동안 서버가 멈추지 않게
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(out, ensure_ascii=False))],
                          isError=not out["ok"])


server = Server("board-helper", on_list_tools=list_tools, on_call_tool=call_tool,
                instructions="정글 학습 게시판의 글을 찾고 읽는 도구. 글을 언급할 때는 [#id] 제목 형식을 쓴다.")


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    db.init()
    anyio.run(main)
