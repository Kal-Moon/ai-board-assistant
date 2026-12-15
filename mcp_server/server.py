"""게시판 MCP 서버 (D4)

게시판 기능(검색 / 글 읽기 / 태그 목록)을 MCP 도구로 공개한다.
- DB 에 직접 붙지 않고 Flask REST API 를 호출 → 검증/소프트삭제 로직은 service 한 곳에서만 관리
- 도구 함수의 docstring 이 곧 LLM 에게 보이는 "도구 설명", 타입 힌트가 곧 inputSchema

실행: python server.py  →  http://127.0.0.1:8001/mcp  (backend 의 MCP_SERVER_URL 과 같아야 함)
"""
import httpx
from mcp.server.fastmcp import FastMCP

API_BASE = "http://localhost:5000/api"
TIMEOUT = 10  # 초. 임베딩 API 호출이 끼어 있어서 너무 짧으면 안 됨

# backend/app/config.py 의 MCP_SERVER_URL 기본값(http://localhost:8001/mcp)에 맞춤. FastMCP 기본 포트는 8000
mcp = FastMCP("qna-board", host="127.0.0.1", port=8001)


@mcp.tool()
def search_posts(query: str, tag: str | None = None) -> list[dict]:
    """게시판에서 질문과 의미가 비슷한 기존 글을 찾는다 (키워드가 아니라 의미 기반 검색).
    답하기 전에 먼저 호출해서 근거가 될 글을 찾을 것.
    결과의 snippet 이 짧으니 자세한 내용은 get_post 로 읽을 것.

    Args:
        query: 검색할 질문 문장
        tag: 이 태그가 붙은 글로만 좁힐 때 (선택). list_tags 결과의 name 값

    Returns:
        [{post_id, title, snippet, score}] — score 가 높을수록 비슷함
    """
    # 입력 검사: 여기서 던진 예외는 FastMCP 가 isError=True 결과로 바꿔서 클라이언트에 돌려줌
    if not query or not query.strip():
        raise ValueError("query 는 비어 있지 않은 문자열이어야 합니다.")

    params = {"q": query.strip()}
    if tag:  # None 을 그대로 넣으면 "tag=None" 문자열로 가버림 → 있을 때만
        params["tag"] = tag

    # /posts?q= 는 키워드 검색이라 agent 의 기존 search_posts(RAG) 와 동작이 달라짐 → /posts/similar 사용
    resp = httpx.get(f"{API_BASE}/posts/similar", params=params, timeout=TIMEOUT)
    resp.raise_for_status()  # 4xx/5xx 면 예외 → isError 결과
    return resp.json()["items"]


@mcp.tool()
def get_post(post_id: int) -> dict:
    """글 하나의 본문과 댓글(답변)을 가져온다.
    search_posts 로 찾은 글의 내용을 근거로 확인할 때 쓴다.
    채택된 답변(accepted_comment_id 와 같은 comment_id)을 가장 믿을 만한 근거로 볼 것.

    Args:
        post_id: 게시글 번호 (search_posts 결과의 post_id)

    Returns:
        글 상세 dict (post_id, title, content, tags ...) + comments: [댓글 목록]
    """
    # 타입 변환(12.0 → 12)은 FastMCP(pydantic)가 해주니 범위만 검사
    if post_id < 1:
        raise ValueError("post_id 는 1 이상의 정수여야 합니다.")

    # 본문. count_view=0 → AI 가 읽을 땐 조회수 안 올림 / 404(없는·삭제된 글) → 예외 → isError
    resp = httpx.get(f"{API_BASE}/posts/{post_id}", params={"count_view": 0}, timeout=TIMEOUT)
    resp.raise_for_status()
    content = resp.json()

    # 댓글. 상세 응답엔 댓글이 없어서 따로 요청 ({"items": [...]} 로 감싸져 있음)
    resp = httpx.get(f"{API_BASE}/posts/{post_id}/comments", timeout=TIMEOUT)
    resp.raise_for_status()
    comments = resp.json()["items"]

    # agent/tools.py 의 get_post 와 같은 모양 (post_id 키는 runner 의 sources 수집이 씀)
    content["comments"] = comments
    return content


@mcp.tool()
def list_tags() -> list[dict]:
    """게시판에서 많이 쓰인 태그와 글 수를 가져온다.
    search_posts 의 tag 값을 고를 때 쓴다 (질문 분야로 검색 범위를 좁히고 싶을 때).

    Returns:
        [{name, count}] — count 가 많은 순
    """
    resp = httpx.get(f"{API_BASE}/tags", timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()["items"]  # GET /api/tags → {"items": [...]}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
