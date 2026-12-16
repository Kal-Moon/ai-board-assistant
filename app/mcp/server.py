"""FastMCP stdio server exposing board assistant tools via FastAPI."""

from time import perf_counter
from typing import Any, Callable, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.mcp.client import BoardApiClient, BoardApiError
from app.mcp.draft import generate_post_draft_payload
from app.mcp.logging import log_mcp_tool_call
from app.mcp.validators import (
    ValidationError,
    validate_key_points,
    validate_limit,
    validate_optional_days,
    validate_optional_query,
    validate_optional_tag,
    validate_post_id,
    validate_post_type,
    validate_question,
    validate_rag_mode,
    validate_search_mode,
    validate_search_top_k,
    validate_top_k,
    validate_topic,
)

mcp = MCPServer("ai-board-assistant")

_api_client: BoardApiClient | None = None
_T = TypeVar("_T")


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


def _summarize_tool_result(tool_name: str, result: Any) -> str:
    if not isinstance(result, dict):
        return f"{tool_name} completed"
    if tool_name == "list_posts":
        return f"returned={result.get('returned_count', 0)} total={result.get('total_matched', 0)}"
    if tool_name == "get_post":
        comments = result.get("comments") or []
        return f"post_id={result.get('id')} comments={len(comments)}"
    if tool_name == "search_posts":
        posts = result.get("posts") or []
        return f"matched={result.get('total_matched', 0)} returned={len(posts)} mode={result.get('mode')}"
    if tool_name == "ask_board_rag":
        sources = result.get("sources") or []
        return f"grounded={result.get('grounded')} sources={len(sources)}"
    if tool_name == "generate_post_draft":
        tags = result.get("suggested_tags") or []
        return f"post_type={result.get('post_type')} tags={len(tags)}"
    return f"{tool_name} completed"


def _run_logged_tool(
    tool_name: str,
    arguments: dict[str, Any],
    fn: Callable[[], _T],
) -> _T:
    started = perf_counter()
    try:
        result = fn()
    except (ValidationError, BoardApiError) as exc:
        duration_ms = (perf_counter() - started) * 1000.0
        log_mcp_tool_call(
            tool_name=tool_name,
            arguments=arguments,
            status="error",
            duration_ms=duration_ms,
            error=str(exc),
        )
        raise ToolError(str(exc)) from exc
    except Exception as exc:
        duration_ms = (perf_counter() - started) * 1000.0
        log_mcp_tool_call(
            tool_name=tool_name,
            arguments=arguments,
            status="error",
            duration_ms=duration_ms,
            error=str(exc),
        )
        raise

    duration_ms = (perf_counter() - started) * 1000.0
    log_mcp_tool_call(
        tool_name=tool_name,
        arguments=arguments,
        status="ok",
        duration_ms=duration_ms,
        result_summary=_summarize_tool_result(tool_name, result),
    )
    return result


@mcp.tool()
def list_posts(limit: int = 20, tag: str | None = None) -> dict[str, Any]:
    """게시판의 최신 게시글 목록을 조회합니다. 필요 시 태그 필터와 개수 제한(1~100)을 적용합니다."""
    def _execute() -> dict[str, Any]:
        validated_limit = validate_limit(limit)
        validated_tag = validate_optional_tag(tag)
        posts = get_api_client().list_posts()
        filtered = _filter_posts_by_tag(posts, validated_tag)
        sliced = filtered[:validated_limit]
        return {
            "total_matched": len(filtered),
            "returned_count": len(sliced),
            "tag_filter": validated_tag,
            "posts": sliced,
        }

    return _run_logged_tool("list_posts", {"limit": limit, "tag": tag}, _execute)


@mcp.tool()
def get_post(post_id: int) -> dict[str, Any]:
    """특정 게시글 ID(1 이상의 정수)의 상세 본문, 태그, 댓글 목록을 조회합니다."""
    def _execute() -> dict[str, Any]:
        validated_id = validate_post_id(post_id)
        return get_api_client().get_post(validated_id)

    return _run_logged_tool("get_post", {"post_id": post_id}, _execute)


@mcp.tool()
def search_posts(
    query: str = "",
    top_k: int = 5,
    tag: str | None = None,
    days: int | None = None,
    mode: str = "hybrid",
) -> dict[str, Any]:
    """LLM 답변 생성 없이 하이브리드/벡터/키워드 검색과 태그·기간(days) 필터로 유사 게시글 목록을 조회합니다."""
    def _execute() -> dict[str, Any]:
        validated_query = validate_optional_query(query)
        validated_top_k = validate_search_top_k(top_k)
        validated_tag = validate_optional_tag(tag)
        validated_days = validate_optional_days(days)
        validated_mode = validate_search_mode(mode)
        if not validated_query and validated_tag is None and validated_days is None:
            raise ValidationError(
                "query, tag, days 중 최소 하나 이상의 검색 조건을 입력해 주세요."
            )
        return get_api_client().search_posts(
            query=validated_query,
            top_k=validated_top_k,
            mode=validated_mode,
            tag=validated_tag,
            days=validated_days,
        )

    return _run_logged_tool(
        "search_posts",
        {
            "query": query,
            "top_k": top_k,
            "tag": tag,
            "days": days,
            "mode": mode,
        },
        _execute,
    )


@mcp.tool()
def ask_board_rag(
    question: str,
    top_k: int = 3,
    mode: str = "hybrid",
) -> dict[str, Any]:
    """게시판 RAG API(/api/rag/ask)를 호출해 질문에 대한 답변과 참고 게시글을 조회합니다."""
    def _execute() -> dict[str, Any]:
        validated_question = validate_question(question)
        validated_top_k = validate_top_k(top_k)
        validated_mode = validate_rag_mode(mode)
        return get_api_client().ask_rag(
            question=validated_question,
            top_k=validated_top_k,
            mode=validated_mode,
        )

    return _run_logged_tool(
        "ask_board_rag",
        {"question": question, "top_k": top_k, "mode": mode},
        _execute,
    )


@mcp.tool()
def generate_post_draft(
    topic: str,
    key_points: list[str] | None = None,
    post_type: str = "question",
) -> dict[str, Any]:
    """DB에 저장하지 않고 기존 게시판 태그를 참고해 제목, 본문 구조, 추천 태그 초안을 생성합니다."""
    def _execute() -> dict[str, Any]:
        validated_topic = validate_topic(topic)
        validated_points = validate_key_points(key_points)
        validated_type = validate_post_type(post_type)
        existing_posts = get_api_client().list_posts()
        return generate_post_draft_payload(
            topic=validated_topic,
            key_points=validated_points,
            post_type=validated_type,
            existing_posts=existing_posts,
        )

    return _run_logged_tool(
        "generate_post_draft",
        {
            "topic": topic,
            "key_points": key_points,
            "post_type": post_type,
        },
        _execute,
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
    "search_posts",
    "set_api_client",
]


if __name__ == "__main__":
    main()
