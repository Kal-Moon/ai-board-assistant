"""게시판 MCP 서버 (D4)

TODO(D4): 아래 뼈대 주석을 풀어서 구현
- 도구 함수의 docstring 이 곧 LLM 에게 보이는 "도구 설명"이므로 구체적으로 쓸 것
"""
# import httpx
# from mcp.server.fastmcp import FastMCP
#
# API_BASE = "http://localhost:5000/api"
# mcp = FastMCP("qna-board")
#
#
# @mcp.tool()
# def search_posts(query: str, tag: str | None = None) -> list[dict]:
#     """게시판에서 질문 글을 검색한다. ..."""
#     # TODO(D4): GET {API_BASE}/posts?q=...
#
#
# @mcp.tool()
# def get_post(post_id: int) -> dict:
#     """글 본문과 댓글을 가져온다."""
#     # TODO(D4)
#
#
# @mcp.tool()
# def list_tags() -> list[dict]:
#     """많이 쓰인 태그 목록 [{name, count}]"""
#     # TODO(D4)
#
#
# if __name__ == "__main__":
#     mcp.run(transport="streamable-http")   # 포트/호스트 설정은 SDK 문서 확인
