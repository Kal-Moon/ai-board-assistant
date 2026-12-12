"""MCP 클라이언트 데모 (설계 §9.8 + 7개 MCP tool 검증). 실행: python scripts/mcp_client_demo.py

MCP 서버를 하위 프로세스로 띄우고 tools/list, tools/call을 보낸 뒤 결과를 docs/mcp_demo_output.txt에 저장한다.
"""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "mcp_demo_output.txt"


def text_of(result):
    return result.content[0].text if result.content else ""


async def run_demo():
    from mcp import Client, StdioServerParameters

    server = StdioServerParameters(command=sys.executable, args=[str(ROOT / "ai" / "mcp_server.py")],
                                   env={"PYTHONUTF8": "1"})
    lines = []
    async with Client(server) as client:
        listed = await client.list_tools()
        lines.append(f"tools ({len(listed.tools)}): " + ", ".join(t.name for t in listed.tools))
        for t in listed.tools:
            lines.append(f"  - {t.name}: {json.dumps(t.input_schema, ensure_ascii=False)}")
        r = await client.call_tool("get_post", {"post_id": 1})
        lines.append("get_post {post_id: 1} -> " + text_of(r)[:300])
        r = await client.call_tool("get_post", {"post_id": 0})
        lines.append("get_post {post_id: 0} -> " + text_of(r))
        r = await client.call_tool("analyze_moderation", {"days": 30})
        lines.append("analyze_moderation {days: 30} -> " + text_of(r)[:320])
        ok = 0
        for _ in range(10):  # 10번 모두 응답이 오면 stdout JSON-RPC 규칙이 지켜진 것이다
            r = await client.call_tool("search_posts", {"days": 7})
            ok += json.loads(text_of(r)).get("ok") is True
        lines.append(f"search_posts {{days: 7}} x 10 -> ok {ok}/10")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


if __name__ == "__main__":
    for line in asyncio.run(run_demo()):
        print(line)
