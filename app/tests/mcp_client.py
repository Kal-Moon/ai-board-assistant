"""MCP 서버를 stdio로 띄우고 실제 MCP 프로토콜로 tool 목록 조회 + 호출, prompt 목록 조회 + 받기. 실행: python app/tests/mcp_client.py"""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import MCPError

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
                           ("get_post", {"post_id": 99999}),
                           ("detect_duplicate", {"title": "프로세스와 스레드 차이가 궁금합니다"})]:
            res = await s.call_tool(name, args)
            assert res.is_error == ("\"ok\": false" in res.content[0].text)  # 실패는 MCP 규격으로도 실패로 표시
            print(f"\n> {name} {args}\n{res.content[0].text[:400]}")

        prompts = (await s.list_prompts()).prompts
        print("\nprompts:", [p.name for p in prompts])
        assert {"check_draft", "weekly_report", "thread_summary", "moderation"} <= {p.name for p in prompts}
        text = (await s.get_prompt("check_draft", {"title": "문맥 교환 비용이 궁금해요"})).messages[0].content.text
        assert "detect_duplicate" in text and "문맥 교환 비용이 궁금해요" in text  # Agent와 같은 지시 + 사용자 입력
        print(f"\n> get_prompt check_draft\n{text[-300:]}")
        for name, args in [("thread_summary", {}), ("thread_summary", {"post_id": "abc"}), ("nope", {})]:
            try:
                await s.get_prompt(name, args)
                raise AssertionError(f"{name} {args}가 통과함")
            except MCPError as e:  # 잘못된 인자는 MCP 오류로 거절
                print(f"> get_prompt {name} {args} -> {e.message}")


asyncio.run(main())
