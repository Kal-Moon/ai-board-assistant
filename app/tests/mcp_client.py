"""MCP 서버를 stdio로 띄우고 실제 MCP 프로토콜로 tool 목록 조회 + 호출, prompt 목록 조회 + 받기,
resource 목록(쪽 나눔) + 읽기. 실행: python app/tests/mcp_client.py"""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS, PaginatedRequestParams

sys.stdout.reconfigure(encoding="utf-8")  # Windows에서 한글 출력이 깨지지 않게
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import db  # noqa: E402  서버가 남긴 tool_logs를 같은 DB에서 확인


async def main():
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(ROOT, "mcp_server.py")],
                                   cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.discover()  # 2026-07-28 스펙: initialize 인사 대신 server/discover, 이후 요청마다 버전을 담아 보냄
        assert s.protocol_version == "2026-07-28", s.protocol_version
        print("protocol:", s.protocol_version)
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

        page1 = await s.list_resources()
        page2 = await s.list_resources(params=PaginatedRequestParams(cursor=page1.next_cursor))
        assert len(page1.resources) == len(page2.resources) == 50  # 글 1만 개를 한 번에 보내지 않는다
        newest = [f"board://posts/{p['id']}" for p in db.list_posts()[:100]]
        assert [r.uri for r in page1.resources + page2.resources] == newest  # 두 쪽이 최신순으로 빈틈없이 이어진다
        assert page1.next_cursor.endswith(f"|{page1.resources[-1].uri.rsplit('/', 1)[1]}")  # cursor = 마지막으로 준 글
        print("\nresources:", [r.title for r in page1.resources[:3]], "... next_cursor", page1.next_cursor)
        templates = (await s.list_resource_templates()).resource_templates
        assert [t.uri_template for t in templates] == ["board://posts/{post_id}"]
        uri = page1.resources[0].uri
        post = json.loads((await s.read_resource(uri)).contents[0].text)
        assert uri == f"board://posts/{post['id']}" and "comments" in post
        last = db.recent_logs("tool_logs", 1)[0]
        assert (last["tool"], json.loads(last["input"])) == ("get_post", {"post_id": post["id"]})  # resource 읽기도 기록됨
        print(f"> read_resource {uri} -> [#{post['id']}] {post['title']} (댓글 {len(post['comments'])}개)")
        for bad in ["board://posts/99999", "board://posts/abc", "board://posts/²", "file:///etc/passwd"]:
            try:
                await s.read_resource(bad)
                raise AssertionError(f"{bad}가 통과함")
            except MCPError as e:
                assert e.code == INVALID_PARAMS
                print(f"> read_resource {bad} -> {e.message}")
        for cursor in ["abc", "50", "2026-12-11T10:00:00|abc", "2026-13-99|31"]:
            try:
                await s.list_resources(params=PaginatedRequestParams(cursor=cursor))
                raise AssertionError(f"잘못된 cursor {cursor}가 통과함")
            except MCPError as e:
                assert e.code == INVALID_PARAMS
                print(f"> list_resources cursor={cursor} -> {e.message}")


asyncio.run(main())
