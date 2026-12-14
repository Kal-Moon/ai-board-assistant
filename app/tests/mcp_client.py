"""MCP 서버를 stdio로 띄우고 실제 MCP 프로토콜로 tool 목록 조회 + 호출. 실행: python app/tests/mcp_client.py"""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.stdout.reconfigure(encoding="utf-8")  # Windows에서 한글 출력이 깨지지 않게
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


async def main():
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(ROOT, "mcp_server.py")],
                                   cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.initialize()
        tools = (await s.list_tools()).tools
        print("tools:", [t.name for t in tools])
        limit = next(t for t in tools if t.name == "search_posts").input_schema["properties"]["limit"]
        assert (limit["minimum"], limit["maximum"]) == (1, 50)  # 외부 앱도 입력 범위를 미리 안다
        assert all(t.description and t.annotations.read_only_hint for t in tools)
        for name, args in [("search_posts", {"query": "문맥 교환", "limit": 2}),
                           ("get_post", {"post_id": 9999}),
                           ("detect_duplicate", {"title": "프로세스와 스레드 차이가 궁금합니다"})]:
            res = await s.call_tool(name, args)
            assert res.is_error == ("\"ok\": false" in res.content[0].text)  # 실패는 MCP 규격으로도 실패로 표시
            print(f"\n> {name} {args}\n{res.content[0].text[:400]}")


asyncio.run(main())
