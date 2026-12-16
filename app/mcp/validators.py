"""Input validators for MCP tools."""

from typing import Literal

RagMode = Literal["hybrid", "vector"]
SearchMode = Literal["hybrid", "vector", "keyword"]
PostType = Literal["question", "troubleshooting", "sharing", "discussion"]

VALID_RAG_MODES: tuple[RagMode, ...] = ("hybrid", "vector")
VALID_SEARCH_MODES: tuple[SearchMode, ...] = ("hybrid", "vector", "keyword")
VALID_POST_TYPES: tuple[PostType, ...] = (
    "question",
    "troubleshooting",
    "sharing",
    "discussion",
)


class ValidationError(ValueError):
    """Raised when an MCP tool receives invalid input arguments."""


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_post_id(post_id: int) -> int:
    if not _is_strict_int(post_id) or post_id < 1:
        raise ValidationError("post_id는 1 이상의 정수여야 합니다.")
    return post_id


def validate_limit(limit: int, *, min_value: int = 1, max_value: int = 100) -> int:
    if not _is_strict_int(limit) or not (min_value <= limit <= max_value):
        raise ValidationError(
            f"limit은 {min_value} 이상 {max_value} 이하의 정수여야 합니다."
        )
    return limit


def validate_optional_tag(tag: str | None) -> str | None:
    if tag is None:
        return None
    if not isinstance(tag, str):
        raise ValidationError("tag는 문자열이어야 합니다.")
    cleaned = tag.strip()
    if not cleaned:
        return None
    if len(cleaned) > 50:
        raise ValidationError("tag는 50자 이하로 입력해 주세요.")
    return cleaned


def validate_question(question: str) -> str:
    if not isinstance(question, str):
        raise ValidationError("question은 문자열이어야 합니다.")
    cleaned = question.strip()
    if not cleaned:
        raise ValidationError("질문(question)을 입력해 주세요.")
    if len(cleaned) > 2000:
        raise ValidationError("질문(question)은 2000자 이하로 입력해 주세요.")
    return cleaned


def validate_top_k(top_k: int) -> int:
    if not _is_strict_int(top_k) or not (1 <= top_k <= 10):
        raise ValidationError("top_k는 1 이상 10 이하의 정수여야 합니다.")
    return top_k


def validate_rag_mode(mode: str) -> RagMode:
    if not isinstance(mode, str):
        raise ValidationError("mode는 'hybrid' 또는 'vector'여야 합니다.")
    cleaned = mode.strip().lower()
    if cleaned not in VALID_RAG_MODES:
        raise ValidationError("mode는 'hybrid' 또는 'vector'만 사용할 수 있습니다.")
    return cleaned  # type: ignore[return-value]


def validate_topic(topic: str) -> str:
    if not isinstance(topic, str):
        raise ValidationError("topic은 문자열이어야 합니다.")
    cleaned = topic.strip()
    if not cleaned:
        raise ValidationError("초안 주제(topic)를 입력해 주세요.")
    if len(cleaned) > 200:
        raise ValidationError("초안 주제(topic)는 200자 이하로 입력해 주세요.")
    return cleaned


def validate_key_points(key_points: list[str] | None) -> list[str]:
    if key_points is None:
        return []
    if not isinstance(key_points, list):
        raise ValidationError("key_points는 문자열 리스트여야 합니다.")

    cleaned_points: list[str] = []
    for item in key_points:
        if not isinstance(item, str):
            raise ValidationError("key_points의 각 항목은 문자열이어야 합니다.")
        cleaned = item.strip()
        if cleaned:
            cleaned_points.append(cleaned)

    if len(cleaned_points) > 10:
        raise ValidationError("key_points는 최대 10개까지 입력할 수 있습니다.")
    return cleaned_points


def validate_post_type(post_type: str) -> PostType:
    if not isinstance(post_type, str):
        raise ValidationError(
            "post_type은 question, troubleshooting, sharing, discussion 중 하나여야 합니다."
        )
    cleaned = post_type.strip().lower()
    if cleaned not in VALID_POST_TYPES:
        raise ValidationError(
            "post_type은 question, troubleshooting, sharing, discussion 중 하나여야 합니다."
        )
    return cleaned  # type: ignore[return-value]


def validate_optional_query(query: str | None) -> str:
    if query is None:
        return ""
    if not isinstance(query, str):
        raise ValidationError("query는 문자열이어야 합니다.")
    cleaned = query.strip()
    if len(cleaned) > 2000:
        raise ValidationError("query는 2000자 이하로 입력해 주세요.")
    return cleaned


def validate_search_top_k(top_k: int) -> int:
    if not _is_strict_int(top_k) or not (1 <= top_k <= 20):
        raise ValidationError("top_k는 1 이상 20 이하의 정수여야 합니다.")
    return top_k


def validate_optional_days(days: int | None) -> int | None:
    if days is None:
        return None
    if not _is_strict_int(days) or not (1 <= days <= 365):
        raise ValidationError("days는 1 이상 365 이하의 정수여야 합니다.")
    return days


def validate_search_mode(mode: str) -> SearchMode:
    if not isinstance(mode, str):
        raise ValidationError("mode는 'hybrid', 'vector', 'keyword' 중 하나여야 합니다.")
    cleaned = mode.strip().lower()
    if cleaned not in VALID_SEARCH_MODES:
        raise ValidationError("mode는 'hybrid', 'vector', 'keyword'만 사용할 수 있습니다.")
    return cleaned  # type: ignore[return-value]

