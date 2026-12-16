"""Request type classifier for the 5 supported board Agent intents."""

import re

from app.agent.types import AgentContext, RequestType, VALID_REQUEST_TYPES

_DUPLICATE_PATTERNS = (
    re.compile(r"중복"),
    re.compile(r"올려도\s*될"),
    re.compile(r"올릴까"),
    re.compile(r"새\s*글로"),
    re.compile(r"작성\s*전\s*점검"),
    re.compile(r"ai로\s*점검", re.IGNORECASE),
    re.compile(r"비슷한\s*(글|질문).*(있|확인|점검)"),
    re.compile(r"이미\s*(있|올라온)\s*(글|질문)"),
)

_WEEKLY_PATTERNS = (
    re.compile(r"주간\s*리포트"),
    re.compile(r"이번\s*주"),
    re.compile(r"최근\s*(\d+\s*일|일주일|한\s*주)"),
    re.compile(r"많이\s*나온\s*(주제|태그|질문)"),
    re.compile(r"(인기|주요)\s*(주제|태그)"),
    re.compile(r"트렌드|동향\s*(정리|요약|알려)"),
    re.compile(r"리포트"),
)

_SUMMARY_PATTERNS = (
    re.compile(r"요약"),
    re.compile(r"댓글\s*(흐름|정리|요약)"),
    re.compile(r"(이\s*게시글|이\s*글|#\d+|\d+번\s*글).*(정리|요약)"),
)

_WRITING_PATTERNS = (
    re.compile(r"(제목|태그|본문\s*구조).*(추천|제안|작성|만들|도와)"),
    re.compile(r"(초안|템플릿|글\s*구조).*(작성|생성|만들|추천|도와)"),
    re.compile(r"글쓰기\s*보조"),
    re.compile(r"어떻게\s*쓰면\s*좋"),
    re.compile(r"글\s*작성.*도와"),
)

_POST_ID_PATTERNS = (
    re.compile(r"#(\d+)"),
    re.compile(r"(\d+)\s*번\s*(게시글|글)"),
    re.compile(r"게시글\s*(\d+)"),
    re.compile(r"post[_\s-]*id\s*[:=]?\s*(\d+)", re.IGNORECASE),
)


def extract_post_id_hint(text: str, context: AgentContext | None = None) -> int | None:
    """Extract a referenced post_id from explicit context or natural language text."""
    if context and context.post_id is not None and context.post_id >= 1:
        return context.post_id
    for pattern in _POST_ID_PATTERNS:
        match = pattern.search(text)
        if match:
            val = int(match.group(1))
            if val >= 1:
                return val
    return None


def classify_request(
    message: str,
    context: AgentContext | None = None,
) -> RequestType:
    """Classify a user request into one of the 5 supported Agent request types."""
    if context and context.requested_type in VALID_REQUEST_TYPES:
        return context.requested_type

    text = (message or "").strip()

    has_draft_context = bool(
        context and ((context.draft_title or "").strip() or (context.draft_body or "").strip())
    )
    if has_draft_context:
        if any(p.search(text) for p in _WRITING_PATTERNS) and not any(
            p.search(text) for p in _DUPLICATE_PATTERNS
        ):
            return "writing_assist"
        return "duplicate_check"

    if any(p.search(text) for p in _DUPLICATE_PATTERNS):
        return "duplicate_check"

    if any(p.search(text) for p in _WEEKLY_PATTERNS):
        return "weekly_report"

    if (context and context.post_id is not None) or any(
        p.search(text) for p in _SUMMARY_PATTERNS
    ):
        if any(p.search(text) for p in _SUMMARY_PATTERNS) or (
            context and context.post_id is not None and "요약" in text
        ):
            return "thread_summary"
        if context and context.post_id is not None and not text:
            return "thread_summary"

    if any(p.search(text) for p in _WRITING_PATTERNS):
        return "writing_assist"

    return "board_qa"
