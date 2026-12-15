"""FastMCP stdio server exposing board assistant tools via FastAPI."""

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.mcp.client import BoardApiClient, BoardApiError
from app.mcp.draft import generate_post_draft_payload
from app.mcp.validators import (
    ValidationError,
    validate_key_points,
    validate_limit,
    validate_optional_tag,
    validate_post_id,
    validate_post_type,
    validate_question,
    validate_rag_mode,
    validate_top_k,
    validate_topic,
)

mcp = MCPServer("ai-board-assistant")

_api_client: BoardApiClient | None = None


def get_api_client() -> BoardApiClient:
    """Return the active BoardApiClient instance."""
    global _api_client
    if _api_client is None:
        _api_client = BoardApiClient()
    return _api_client


def set_api_client(client: BoardApiClient | None) -> None:
    """Override the BoardApiClient instance (primarily for testing)."""
    global _api_client
    _api_client = client


def _filter_posts_by_tag(
    posts: list[dict[str, Any]],
    tag: str | None,
) -> list[dict[str, Any]]:
    if tag is None:
        return posts
    target = tag.lower()
    return [
        post
        for post in posts
        if any(
            isinstance(item, str) and item.strip().lower() == target
            for item in (post.get("tags") or [])
        )
    ]


@mcp.tool()
def list_posts(limit: int = 20, tag: str | None = None) -> dict[str, Any]:
    """게시판의 최신 게시글 목록을 조회합니다. 필요 시 태그 필터와 개수 제한(1~100)을 적용합니다."""
    try:
        validated_limit = validate_limit(limit)
        validated_tag = validate_optional_tag(tag)
        posts = get_api_client().list_posts()
    except (ValidationError, BoardApiError) as exc:
        raise ToolError(str(exc)) from exc

    filtered = _filter_posts_by_tag(posts, validated_tag)
    sliced = filtered[:validated_limit]

    return {
        "total_matched": len(filtered),
        "returned_count": len(sliced),
        "tag_filter": validated_tag,
        "posts": sliced,
    }


@mcp.tool()
def get_post(post_id: int) -> dict[str, Any]:
    """특정 게시글 ID(1 이상의 정수)의 상세 본문, 태그, 댓글 목록을 조회합니다."""
    try:
        validated_id = validate_post_id(post_id)
        return get_api_client().get_post(validated_id)
    except (ValidationError, BoardApiError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def ask_board_rag(
    question: str,
    top_k: int = 3,
    mode: str = "hybrid",
) -> dict[str, Any]:
    """게시판 RAG API(/api/rag/ask)를 호출해 질문에 대한 답변과 참고 게시글을 조회합니다."""
    try:
        validated_question = validate_question(question)
        validated_top_k = validate_top_k(top_k)
        validated_mode = validate_rag_mode(mode)
        return get_api_client().ask_rag(
            question=validated_question,
            top_k=validated_top_k,
            mode=validated_mode,
        )
    except (ValidationError, BoardApiError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool()
def generate_post_draft(
    topic: str,
    key_points: list[str] | None = None,
    post_type: str = "question",
) -> dict[str, Any]:
    """DB에 저장하지 않고 기존 게시판 태그를 참고해 제목, 본문 구조, 추천 태그 초안을 생성합니다."""
    try:
        validated_topic = validate_topic(topic)
        validated_points = validate_key_points(key_points)
        validated_type = validate_post_type(post_type)
        existing_posts = get_api_client().list_posts()
    except (ValidationError, BoardApiError) as exc:
        raise ToolError(str(exc)) from exc

    return generate_post_draft_payload(
        topic=validated_topic,
        key_points=validated_points,
        post_type=validated_type,
        existing_posts=existing_posts,
    )


def main() -> None:
    """Run the MCP server over stdio."""
    mcp.run(transport="stdio")


__all__ = [
    "BoardApiError",
    "ValidationError",
    "ask_board_rag",
    "generate_post_draft",
    "get_api_client",
    "get_post",
    "list_posts",
    "main",
    "mcp",
    "set_api_client",
]


if __name__ == "__main__":
    main()
