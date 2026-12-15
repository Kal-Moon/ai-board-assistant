"""Rule-based and template-driven post draft generator (zero LLM API cost)."""

from collections import Counter
import re
from typing import Any

from app.mcp.validators import PostType

POST_TYPE_PREFIXES: dict[PostType, str] = {
    "question": "[질문]",
    "troubleshooting": "[트러블슈팅]",
    "sharing": "[공유]",
    "discussion": "[토론]",
}

POST_TYPE_FALLBACK_TAGS: dict[PostType, list[str]] = {
    "question": ["정글Q&A"],
    "troubleshooting": ["트러블슈팅", "디버깅"],
    "sharing": ["회고"],
    "discussion": ["협업"],
}

TOKEN_PATTERN = re.compile(r"[0-9A-Za-z가-힣+#._-]{2,}")


def _extract_tokens(text: str) -> list[str]:
    seen: set[str] = set()
    tokens: list[str] = []
    for match in TOKEN_PATTERN.findall(text):
        lowered = match.lower()
        if lowered not in seen:
            seen.add(lowered)
            tokens.append(match)
    return tokens


def _format_bullets(items: list[str], placeholder: str) -> str:
    if not items:
        return f"- {placeholder}"
    return "\n".join(f"- {item}" for item in items)


def build_draft_title(topic: str, post_type: PostType) -> str:
    """Create a structured draft title with a type prefix if not already present."""
    if topic.startswith("[") and "]" in topic[:20]:
        return topic
    prefix = POST_TYPE_PREFIXES[post_type]
    return f"{prefix} {topic}"


def build_draft_body(
    topic: str,
    key_points: list[str],
    post_type: PostType,
) -> str:
    """Create a markdown body template tailored to the post type."""
    bullets = _format_bullets(key_points, "핵심 내용이나 배경을 정리해 주세요.")

    if post_type == "troubleshooting":
        return (
            f"## 1. 문제 상황\n"
            f"- 주제: {topic}\n"
            f"{bullets}\n\n"
            f"## 2. 원인 분석\n"
            f"- 에러 메시지 또는 재현 조건을 적어 주세요.\n\n"
            f"## 3. 해결 방법\n"
            f"- 적용한 수정 내용과 결과를 정리해 주세요.\n\n"
            f"## 4. 배운 점 / 참고 자료\n"
            f"- 비슷한 문제를 겪을 팀원을 위한 팁을 남겨 주세요."
        )

    if post_type == "sharing":
        return (
            f"## 1. 주제 소개\n"
            f"- {topic}\n\n"
            f"## 2. 핵심 정리\n"
            f"{bullets}\n\n"
            f"## 3. 적용 예시 / 실험 결과\n"
            f"- 코드, 수치, 스크린샷 등을 추가해 주세요.\n\n"
            f"## 4. 요약 및 참고 링크\n"
            f"- 한 줄 결론과 참고 자료를 정리해 주세요."
        )

    if post_type == "discussion":
        return (
            f"## 1. 논의 배경\n"
            f"- 주제: {topic}\n\n"
            f"## 2. 고려 중인 선택지 / 쟁점\n"
            f"{bullets}\n\n"
            f"## 3. 장단점 비교\n"
            f"- 각 선택지의 트레이드오프를 적어 주세요.\n\n"
            f"## 4. 의견 요청\n"
            f"- 팀원들의 경험이나 추천 방향을 댓글로 남겨 주세요."
        )

    # Default: question
    return (
        f"## 1. 질문 요약\n"
        f"- {topic}\n\n"
        f"## 2. 현재 상황 및 핵심 포인트\n"
        f"{bullets}\n\n"
        f"## 3. 시도해 본 내용\n"
        f"- 이미 확인한 문서, 코드, 테스트 결과를 적어 주세요.\n\n"
        f"## 4. 궁금한 점\n"
        f"- 구체적으로 어떤 부분의 답변이 필요한지 적어 주세요."
    )


def recommend_tags(
    topic: str,
    key_points: list[str],
    post_type: PostType,
    existing_posts: list[dict[str, Any]],
    *,
    max_tags: int = 5,
) -> list[str]:
    """Recommend tags using existing board tags and keyword overlap."""
    combined_text = " ".join([topic, *key_points])
    combined_lower = combined_text.lower()
    query_tokens = [token.lower() for token in _extract_tokens(combined_text)]

    tag_canonical: dict[str, str] = {}
    tag_scores: Counter[str] = Counter()

    for post in existing_posts:
        raw_tags = post.get("tags") or []
        post_text_lower = f"{post.get('title', '')} {post.get('body', '')}".lower()
        overlap_count = sum(1 for token in query_tokens if token in post_text_lower)

        for raw_tag in raw_tags:
            if not isinstance(raw_tag, str):
                continue
            tag = raw_tag.strip()
            if not tag:
                continue
            key = tag.lower()
            tag_canonical.setdefault(key, tag)

            # Strong match: tag text appears directly in the draft topic/key points.
            if key in combined_lower:
                tag_scores[key] += 10
            # Secondary match: tag belongs to posts sharing keywords with the topic.
            elif overlap_count > 0:
                tag_scores[key] += overlap_count

    selected: list[str] = []
    selected_lower: set[str] = set()

    for key, _score in tag_scores.most_common():
        if len(selected) >= max_tags:
            break
        canonical = tag_canonical[key]
        if key not in selected_lower:
            selected.append(canonical)
            selected_lower.add(key)

    # Add post_type fallback tags if still below limit (preferring tags already on the board).
    for fallback_tag in POST_TYPE_FALLBACK_TAGS[post_type]:
        if len(selected) >= max_tags:
            break
        key = fallback_tag.lower()
        if key in selected_lower:
            continue
        if key in tag_canonical or not selected:
            selected.append(tag_canonical.get(key, fallback_tag))
            selected_lower.add(key)

    # Final fallback: use core tokens from the topic if no tags were matched at all.
    if not selected:
        for token in _extract_tokens(topic):
            if len(selected) >= min(max_tags, 3):
                break
            key = token.lower()
            if key not in selected_lower:
                selected.append(token)
                selected_lower.add(key)

    return selected


def generate_post_draft_payload(
    *,
    topic: str,
    key_points: list[str],
    post_type: PostType,
    existing_posts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble the complete post draft payload without mutating board state."""
    existing_tag_set = {
        tag.strip().lower()
        for post in existing_posts
        for tag in (post.get("tags") or [])
        if isinstance(tag, str) and tag.strip()
    }
    return {
        "title": build_draft_title(topic, post_type),
        "body_structure": build_draft_body(topic, key_points, post_type),
        "suggested_tags": recommend_tags(
            topic,
            key_points,
            post_type,
            existing_posts,
        ),
        "post_type": post_type,
        "reference_tag_count": len(existing_tag_set),
        "saved": False,
    }
