"""MCP 서버 (stdio). Claude Desktop 등 MCP 클라이언트에 연결하거나 `python tests/mcp_client.py`로 확인.

tool 본체는 mcp_tools.py에 있고, 여기서는 MCP 규격으로 노출만 한다 (검증·로그는 call_tool에서 공통 처리).
"""
import json

from mcp.server.mcpserver import MCPServer  # mcp 2.x (1.x의 FastMCP)

import db
import mcp_tools

db.init()
mcp = MCPServer("board-helper")


def _run(name, **args):
    return json.dumps(mcp_tools.call_tool(name, {k: v for k, v in args.items() if v is not None}),
                      ensure_ascii=False)


@mcp.tool()
def search_posts(query: str | None = None, tag: str | None = None, date_from: str | None = None,
                 date_to: str | None = None, limit: int = 5) -> str:
    """키워드(의미 유사도), 태그, 기간(YYYY-MM-DD)으로 게시글을 검색한다."""
    return _run("search_posts", query=query, tag=tag, date_from=date_from, date_to=date_to, limit=limit)


@mcp.tool()
def get_post(post_id: int) -> str:
    """게시글 ID로 본문, 태그, 댓글 전체를 조회한다."""
    return _run("get_post", post_id=post_id)


@mcp.tool()
def summarize_thread(post_id: int) -> str:
    """게시글과 댓글 흐름을 요약하고 분위기(논쟁 여부)를 판단한다."""
    return _run("summarize_thread", post_id=post_id)


@mcp.tool()
def suggest_tags(title: str, body: str = "") -> str:
    """제목과 본문을 보고 기존 게시판 태그 중에서 추천한다."""
    return _run("suggest_tags", title=title, body=body)


@mcp.tool()
def detect_duplicate(title: str, body: str = "") -> str:
    """새 글 초안과 유사한 기존 게시글을 찾아 중복 가능성을 판단한다."""
    return _run("detect_duplicate", title=title, body=body)


if __name__ == "__main__":
    mcp.run()
