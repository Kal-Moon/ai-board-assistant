"""게시판 tool: 입력 스키마, 구현, 등록, 실행, 호출 로그.

Agent, MCP 서버, API가 모두 call_tool() 하나를 거친다.
tool은 예외를 밖으로 던지지 않고 항상 {"ok": ...} 형태의 응답을 돌려준다.
"""

import json
import logging
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

import config
import db
import llm
import rag
from llm import LLMError
from rag import IndexNotReady


# --- 오류 코드 ---

UNKNOWN_TOOL = "UNKNOWN_TOOL"
INVALID_INPUT = "INVALID_INPUT"
NOT_FOUND = "NOT_FOUND"
LLM_ERROR = "LLM_ERROR"
INDEX_NOT_READY = "INDEX_NOT_READY"
INTERNAL = "INTERNAL"


class ToolError(Exception):
    """tool 실행 중 생긴 오류. registry가 오류 응답으로 바꾼다."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# --- 공통 정리 함수 ---

TAG_MAX_LENGTH = 30


def clean_tags(raw, existing, max_tags):
    """모델이 만든 태그 목록을 정리한다. 기존 태그와 대소문자만 다르면 기존 표기로 맞춘다."""
    canonical = {name.lower(): name for name in existing}
    tags, seen = [], set()
    for tag in raw if isinstance(raw, list) else []:
        if not isinstance(tag, str):
            continue
        tag = tag.strip().lstrip("#").strip()
        if not tag or len(tag) > TAG_MAX_LENGTH or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        tags.append(canonical.get(tag.lower(), tag))
        if len(tags) == max_tags:
            break
    return tags


def clean_text_list(raw, max_items):
    items = [item.strip() for item in raw if isinstance(item, str) and item.strip()] if isinstance(raw, list) else []
    return items[:max_items]


# --- 입력 스키마. 입력 검증과 LLM, MCP에 넘기는 tool 정의에 함께 쓴다 ---

class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_empty_optionals(cls, data):
        # 모델이 쓰지 않는 선택 인자를 ""나 []로 채워 보내는 경우가 있어 없는 값으로 취급한다.
        if not isinstance(data, dict):
            return data
        cleaned = {}
        for key, value in data.items():
            field = cls.model_fields.get(key)
            is_blank = value is None or value == [] or (isinstance(value, str) and not value.strip())
            if field is not None and not field.is_required() and is_blank:
                continue
            cleaned[key] = value
        return cleaned


class SearchPostsInput(ToolInput):
    keyword: str | None = Field(
        None, min_length=1, max_length=100, description="제목과 본문에서 찾을 검색어. 공백으로 나누면 모든 단어를 포함한 글만 찾는다."
    )
    tags: list[str] | None = Field(None, max_length=5, description="태그 목록. 하나라도 붙어 있는 글을 찾는다.")
    date_from: str | None = Field(None, description="작성일 시작 (YYYY-MM-DD, 포함)")
    date_to: str | None = Field(None, description="작성일 끝 (YYYY-MM-DD, 포함)")
    limit: int = Field(10, ge=1, le=20, description="최대 결과 수 (1~20)")

    @field_validator("date_from", "date_to")
    @classmethod
    def _valid_date(cls, value):
        if value is None:
            return value
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise ValueError("날짜는 YYYY-MM-DD 형식이어야 합니다.") from None
        return parsed.isoformat()

    @model_validator(mode="after")
    def _has_condition(self):
        if not (self.keyword or self.tags or self.date_from or self.date_to):
            raise ValueError("keyword, tags, date_from, date_to 중 하나 이상을 지정해야 합니다.")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from은 date_to보다 늦을 수 없습니다.")
        return self


class GetPostInput(ToolInput):
    post_id: int = Field(gt=0, description="게시글 ID")


class DetectDuplicateInput(ToolInput):
    title: str | None = Field(None, max_length=200, description="새 글의 제목 (없어도 된다)")
    body: str = Field(min_length=10, max_length=5000, description="새 글의 본문 또는 질문 초안 (10자 이상)")
    top_k: int = Field(5, ge=1, le=10, description="돌려줄 유사 게시글 수 (1~10)")


class SuggestTagsInput(ToolInput):
    title: str | None = Field(None, max_length=200, description="글의 제목 (없어도 된다)")
    body: str = Field(min_length=10, max_length=5000, description="글의 본문 (10자 이상)")
    max_tags: int = Field(4, ge=1, le=5, description="추천할 태그 수 (1~5)")


class SummarizeThreadInput(ToolInput):
    post_id: int = Field(gt=0, description="요약할 게시글 ID")


class CreatePostDraftInput(ToolInput):
    topic: str = Field(min_length=5, max_length=1000, description="쓰려는 글의 주제나 질문 (5자 이상)")
    notes: str | None = Field(None, max_length=3000, description="글에 넣고 싶은 내용 메모 (없어도 된다)")


class RagSearchInput(ToolInput):
    query: str = Field(min_length=2, max_length=1000, description="찾고 싶은 내용을 설명하는 문장 (2자 이상)")
    top_k: int = Field(5, ge=1, le=10, description="돌려줄 게시글 수 (1~10)")


def json_schema(model):
    """pydantic 스키마를 여러 LLM API가 받아들이는 단순한 JSON Schema로 바꾼다."""
    schema = model.model_json_schema()
    properties = {}
    for name, prop in schema.get("properties", {}).items():
        prop = dict(prop)
        prop.pop("title", None)
        prop.pop("default", None)
        # Optional 필드의 anyOf [X, null]을 X로 편다.
        options = [option for option in prop.pop("anyOf", []) if option.get("type") != "null"]
        if options:
            prop = {**options[0], **prop}
        properties[name] = prop
    return {
        "type": "object",
        "properties": properties,
        "required": schema.get("required", []),
        "additionalProperties": False,
    }


# --- search_posts ---

def _search_posts(conn, params):
    posts = db.search_posts(
        conn,
        terms=params.keyword.split() if params.keyword else (),
        tags=params.tags or (),
        date_from=params.date_from,
        date_to=params.date_to,
        limit=params.limit,
    )
    return {"posts": posts, "count": len(posts)}


# --- get_post ---

def load_post(conn, post_id):
    post = db.get_post(conn, post_id)
    if post is None:
        raise ToolError(NOT_FOUND, f"게시글 {post_id}을(를) 찾을 수 없습니다.")
    return post


def _get_post(conn, params):
    return {"post": load_post(conn, params.post_id)}


# --- detect_duplicate ---

def duplicate_level(score):
    if score >= config.DUP_HIGH_SCORE:
        return "high"
    if score >= config.DUP_MEDIUM_SCORE:
        return "medium"
    return "low"


def _detect_duplicate(conn, params):
    query = f"{params.title}\n{params.body}" if params.title else params.body
    posts = rag.search_posts(query, params.top_k)
    candidates = [{"post_id": post["post_id"], "title": post["title"], "score": post["score"]} for post in posts]
    max_score = max((candidate["score"] for candidate in candidates), default=0.0)
    return {"candidates": candidates, "max_score": max_score, "level": duplicate_level(max_score)}


# --- suggest_tags ---

SUGGEST_TAGS_PROMPT = """당신은 학습 게시판의 태그 추천 도우미입니다.
글의 제목과 본문을 보고 검색에 도움이 되는 태그를 추천하세요.

규칙:
- [기존 태그] 목록에 맞는 태그가 있으면 그 표기를 그대로 사용합니다.
- 맞는 기존 태그가 없을 때만 새 태그를 만듭니다. 새 태그는 짧은 영문 소문자나 널리 쓰는 약어로 씁니다.
- 글의 핵심 주제를 나타내는 태그부터 적습니다.

반드시 아래 JSON 객체 하나만 출력하세요.
{"tags": ["태그1", "태그2"]}"""


def _suggest_tags(conn, params):
    existing = db.list_tag_names(conn)
    user = (
        f"[기존 태그]\n{', '.join(existing) or '없음'}\n\n"
        f"[제목]\n{params.title or '(없음)'}\n\n"
        f"[본문]\n{params.body}\n\n"
        f"태그를 최대 {params.max_tags}개 추천하세요."
    )
    data = llm.chat_json([{"role": "system", "content": SUGGEST_TAGS_PROMPT}, {"role": "user", "content": user}])
    tags = clean_tags(data.get("tags"), existing, params.max_tags)
    if not tags:
        raise ToolError(LLM_ERROR, "모델이 사용할 수 있는 태그를 돌려주지 않았습니다.")
    known = {name.lower() for name in existing}
    return {"tags": tags, "existing": [tag for tag in tags if tag.lower() in known]}


# --- summarize_thread ---

SUMMARIZE_PROMPT = """당신은 학습 게시판의 스레드 요약 도우미입니다.
게시글 본문과 댓글을 읽고 한국어로 요약하세요.

규칙:
- summary에는 질문이 무엇이고 댓글에서 어떤 결론이 났는지 2~4문장으로 적습니다.
- key_points에는 댓글 흐름의 핵심을 순서대로 3~5개 적습니다. 의견이 갈린 부분이 있으면 양쪽을 모두 적습니다.
- 글과 댓글에 없는 내용은 덧붙이지 않습니다.
- 댓글이 없으면 본문만 요약하고, key_points에 댓글이 아직 없다는 점을 적습니다.

반드시 아래 JSON 객체 하나만 출력하세요.
{"summary": "요약", "key_points": ["핵심 1", "핵심 2"]}"""


def _summarize_thread(conn, params):
    post = load_post(conn, params.post_id)
    comments = "\n".join(f"- {comment['author']}: {comment['body']}" for comment in post["comments"])
    user = (
        f"[제목]\n{post['title']}\n\n"
        f"[본문] (작성자 {post['author']})\n{post['body']}\n\n"
        f"[댓글 {len(post['comments'])}개]\n{comments or '(댓글 없음)'}"
    )
    data = llm.chat_json([{"role": "system", "content": SUMMARIZE_PROMPT}, {"role": "user", "content": user}])
    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ToolError(LLM_ERROR, "모델이 요약을 돌려주지 않았습니다.")
    return {
        "post_id": post["id"],
        "title": post["title"],
        "summary": summary.strip(),
        "key_points": clean_text_list(data.get("key_points"), 5),
        "comment_count": len(post["comments"]),
    }


# --- create_post_draft ---

DRAFT_PROMPT = """당신은 학습 게시판의 글쓰기 도우미입니다.
사용자가 쓰려는 주제를 보고 게시글 초안의 뼈대를 한국어로 만드세요.

규칙:
- title은 무엇을 묻는지 한눈에 알 수 있는 구체적인 한 문장으로 씁니다.
- body_outline에는 본문에 들어갈 항목을 순서대로 3~5개 적습니다. (예: 배경, 시도한 것, 막힌 부분, 구체적인 질문)
- tags는 [기존 태그]에 맞는 것이 있으면 그 표기를 그대로 쓰고, 없을 때만 짧은 영문 태그를 만듭니다. 최대 4개.
- 사용자가 주지 않은 사실을 지어내지 않습니다.

반드시 아래 JSON 객체 하나만 출력하세요.
{"title": "제목", "body_outline": ["항목 1", "항목 2"], "tags": ["태그1"]}"""

DRAFT_MAX_TAGS = 4


def _create_post_draft(conn, params):
    existing = db.list_tag_names(conn)
    user = (
        f"[기존 태그]\n{', '.join(existing) or '없음'}\n\n"
        f"[주제]\n{params.topic}\n\n"
        f"[메모]\n{params.notes or '(없음)'}"
    )
    data = llm.chat_json([{"role": "system", "content": DRAFT_PROMPT}, {"role": "user", "content": user}])
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ToolError(LLM_ERROR, "모델이 제목 초안을 돌려주지 않았습니다.")
    return {
        "title": title.strip()[:200],
        "body_outline": clean_text_list(data.get("body_outline"), 6),
        "tags": clean_tags(data.get("tags"), existing, DRAFT_MAX_TAGS),
    }


# --- rag_search ---

EXCERPT_LENGTH = 200


def _rag_search(conn, params):
    posts = rag.search_posts(params.query, params.top_k)
    results = [
        {
            "post_id": post["post_id"],
            "title": post["title"],
            "score": post["score"],
            "excerpt": rag.strip_prefix(post["chunks"][0]["text"])[:EXCERPT_LENGTH],
        }
        for post in posts
    ]
    return {"results": results}


# --- 등록과 실행 ---

logger = logging.getLogger(__name__)

ARGS_LOG_LIMIT = 4000


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable


TOOLS = {
    tool.name: tool
    for tool in [
        Tool(
            "search_posts",
            "키워드, 태그, 작성일 범위로 게시글을 찾는다. 조건을 하나 이상 지정해야 한다. 최신 글부터 돌려준다.",
            SearchPostsInput,
            _search_posts,
        ),
        Tool(
            "get_post",
            "게시글 ID로 제목, 본문, 태그, 댓글 전체를 가져온다.",
            GetPostInput,
            _get_post,
        ),
        Tool(
            "detect_duplicate",
            "새로 쓰려는 글과 내용이 비슷한 기존 게시글을 찾고 중복 가능성(high, medium, low)을 판단한다.",
            DetectDuplicateInput,
            _detect_duplicate,
        ),
        Tool(
            "suggest_tags",
            "글의 제목과 본문을 보고 어울리는 태그를 추천한다. 게시판에 이미 있는 태그를 우선 사용한다.",
            SuggestTagsInput,
            _suggest_tags,
        ),
        Tool(
            "summarize_thread",
            "게시글 본문과 댓글 흐름을 요약하고 핵심 포인트를 뽑는다.",
            SummarizeThreadInput,
            _summarize_thread,
        ),
        Tool(
            "create_post_draft",
            "쓰려는 주제를 받아 게시글 제목, 본문 구조, 태그 초안을 만든다.",
            CreatePostDraftInput,
            _create_post_draft,
        ),
        Tool(
            "rag_search",
            "질문이나 설명 문장과 의미가 비슷한 게시글을 찾는다. 정확한 단어를 몰라도 내용으로 찾을 수 있다.",
            RagSearchInput,
            _rag_search,
        ),
    ]
}


def tool_definitions(names=None):
    """LLM과 MCP에 넘길 tool 정의 목록을 만든다."""
    selected = TOOLS.values() if names is None else [TOOLS[name] for name in names]
    return [
        {"name": tool.name, "description": tool.description, "parameters": json_schema(tool.input_model)}
        for tool in selected
    ]


def _validation_message(error):
    parts = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        parts.append(f"{location}: {message}" if location else message)
    return "; ".join(parts)


def _execute(conn, name, args):
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(UNKNOWN_TOOL, f"등록되지 않은 tool입니다: {name}")
    if not isinstance(args, dict):
        raise ToolError(INVALID_INPUT, "tool 인자는 JSON 객체여야 합니다.")
    try:
        params = tool.input_model.model_validate(args)
    except ValidationError as error:
        raise ToolError(INVALID_INPUT, _validation_message(error)) from error
    try:
        return tool.run(conn, params)
    except LLMError as error:
        raise ToolError(LLM_ERROR, str(error)) from error
    except IndexNotReady as error:
        raise ToolError(INDEX_NOT_READY, str(error)) from error


def _log(conn, run_id, caller, name, args, error, duration_ms):
    try:
        args_json = json.dumps(args, ensure_ascii=False, default=str)[:ARGS_LOG_LIMIT]
        with conn:
            conn.execute(
                """
                INSERT INTO tool_logs
                  (run_id, caller, tool, args_json, ok, error_code, error_message, duration_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    caller,
                    str(name),
                    args_json,
                    0 if error else 1,
                    error.code if error else None,
                    error.message if error else None,
                    duration_ms,
                    db.now_iso(),
                ),
            )
    except Exception:
        logger.exception("tool 호출 로그를 저장하지 못했습니다.")


def call_tool(conn, name, args, caller, run_id=None):
    """tool을 실행하고 {"ok": True, "tool", "data"} 또는 {"ok": False, "tool", "error"}를 돌려준다."""
    started = time.perf_counter()
    data, error = None, None
    try:
        data = _execute(conn, name, args)
    except ToolError as tool_error:
        error = tool_error
    except Exception:
        logger.exception("tool 실행 중 예상하지 못한 오류: %s", name)
        error = ToolError(INTERNAL, "tool 실행 중 내부 오류가 발생했습니다.")
    duration_ms = int((time.perf_counter() - started) * 1000)

    _log(conn, run_id, caller, name, args, error, duration_ms)

    if error:
        return {"ok": False, "tool": name, "error": {"code": error.code, "message": error.message}}
    return {"ok": True, "tool": name, "data": data}
