"""Core Agent execution engine with MCP stdio tools, Gemini Function Calling, and guardrails."""

import asyncio
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from time import perf_counter
from typing import Any, Callable
import uuid

from google.genai import types

from app.agent.classifier import classify_request, extract_post_id_hint
from app.agent.logging import log_agent_run
from app.agent.mcp_client import McpToolExecutor, StdioMcpToolExecutor
from app.agent.types import (
    AgentConfigError,
    AgentContext,
    AgentRuntimeError,
    McpToolOutcome,
    McpToolSpec,
    REQUEST_TYPE_LABELS,
    RequestType,
    ToolCallTrace,
)
from app.rag import RagConfigError, get_chat_model, get_gemini_client

DEFAULT_MAX_STEPS = 5
MAX_ALLOWED_STEPS = 10

ExecutorFactory = Callable[[str | None], McpToolExecutor]
_executor_factory: ExecutorFactory | None = None


def set_executor_factory(factory: ExecutorFactory | None) -> None:
    """Override the MCP tool executor factory (primarily for tests)."""
    global _executor_factory
    _executor_factory = factory


def create_default_executor(board_api_base_url: str | None = None) -> McpToolExecutor:
    """Create the configured MCP tool executor (defaults to real stdio ClientSession)."""
    if _executor_factory is not None:
        return _executor_factory(board_api_base_url)
    return StdioMcpToolExecutor(board_api_base_url=board_api_base_url)


def get_default_max_steps() -> int:
    raw = os.getenv("AGENT_MAX_STEPS", "").strip()
    if not raw:
        return DEFAULT_MAX_STEPS
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_MAX_STEPS
    return max(1, min(parsed, MAX_ALLOWED_STEPS))


@dataclass(slots=True)
class ModelFunctionCall:
    name: str
    args: dict[str, Any]
    call_id: str | None = None


@dataclass(slots=True)
class ModelTurn:
    text: str = ""
    function_calls: list[ModelFunctionCall] = field(default_factory=list)
    raw_content: Any = None


class AgentModelClient:
    """Interface for LLM turns supporting tool calling (easily mockable in tests)."""

    async def generate(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        tool_specs: list[McpToolSpec] | None,
        force_tool_call: bool = False,
    ) -> ModelTurn:
        raise NotImplementedError


def _sanitize_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Normalize MCP JSON Schema for Gemini FunctionDeclaration compatibility."""
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}

    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null = [
            branch
            for branch in schema["anyOf"]
            if isinstance(branch, dict) and branch.get("type") != "null"
        ]
        chosen = dict(non_null[0]) if non_null else {"type": "string"}
        if "description" in schema and "description" not in chosen:
            chosen["description"] = schema["description"]
        return _sanitize_json_schema(chosen)

    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("title", "default", "$defs", "additionalProperties"):
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned["properties"] = {
                prop_name: _sanitize_json_schema(prop_schema)
                for prop_name, prop_schema in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            cleaned["items"] = _sanitize_json_schema(value)
        else:
            cleaned[key] = value

    if "type" not in cleaned and "properties" in cleaned:
        cleaned["type"] = "object"
    return cleaned


def _build_gemini_tools(tool_specs: list[McpToolSpec]) -> list[types.Tool]:
    declarations = [
        types.FunctionDeclaration(
            name=spec.name,
            description=spec.description,
            parameters_json_schema=_sanitize_json_schema(spec.input_schema),
        )
        for spec in tool_specs
    ]
    return [types.Tool(function_declarations=declarations)]


class GeminiModelClient(AgentModelClient):
    """Gemini Function Calling client backed by google-genai."""

    def __init__(self, *, model_name: str | None = None) -> None:
        self._model_name = model_name

    def _generate_sync(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        tool_specs: list[McpToolSpec] | None,
        force_tool_call: bool,
    ) -> ModelTurn:
        try:
            client = get_gemini_client()
        except RagConfigError as exc:
            raise AgentConfigError(str(exc)) from exc

        model = self._model_name or get_chat_model()
        config_kwargs: dict[str, Any] = {
            "temperature": 0.2,
            "system_instruction": system_instruction,
        }

        if tool_specs:
            config_kwargs["tools"] = _build_gemini_tools(tool_specs)
            mode = (
                types.FunctionCallingConfigMode.ANY
                if force_tool_call
                else types.FunctionCallingConfigMode.AUTO
            )
            config_kwargs["tool_config"] = types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode=mode)
            )

        try:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except Exception as exc:
            raise AgentRuntimeError(f"Gemini Agent 호출 중 오류가 발생했습니다: {exc}") from exc

        candidate_content = None
        if response.candidates:
            candidate_content = response.candidates[0].content

        calls: list[ModelFunctionCall] = []
        text_parts: list[str] = []

        if candidate_content and candidate_content.parts:
            for part in candidate_content.parts:
                fn_call = getattr(part, "function_call", None)
                if fn_call and getattr(fn_call, "name", None):
                    raw_args = getattr(fn_call, "args", None) or {}
                    calls.append(
                        ModelFunctionCall(
                            name=str(fn_call.name),
                            args=dict(raw_args),
                            call_id=getattr(fn_call, "id", None),
                        )
                    )
                elif getattr(part, "text", None) and not getattr(part, "thought", False):
                    text_parts.append(str(part.text))

        text = "\n".join(text_parts).strip()
        if not text and not calls:
            text = (getattr(response, "text", None) or "").strip()

        return ModelTurn(
            text=text,
            function_calls=calls,
            raw_content=candidate_content,
        )

    async def generate(
        self,
        *,
        contents: list[Any],
        system_instruction: str,
        tool_specs: list[McpToolSpec] | None,
        force_tool_call: bool = False,
    ) -> ModelTurn:
        return await asyncio.to_thread(
            self._generate_sync,
            contents=contents,
            system_instruction=system_instruction,
            tool_specs=tool_specs,
            force_tool_call=force_tool_call,
        )


def _canonical_args(args: dict[str, Any]) -> str:
    return json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)


def _summarize_outcome(tool_name: str, outcome: McpToolOutcome) -> str:
    if outcome.is_error:
        return f"error: {outcome.raw_text[:120]}"
    payload = outcome.payload
    if not isinstance(payload, dict):
        return f"{tool_name} ok"
    if tool_name == "search_posts":
        posts = payload.get("posts") or []
        return f"matched={payload.get('total_matched', len(posts))}, returned={len(posts)}"
    if tool_name == "get_post":
        comments = payload.get("comments") or []
        return f"post_id={payload.get('id')}, comments={len(comments)}"
    if tool_name == "list_posts":
        return f"returned={payload.get('returned_count', 0)}/{payload.get('total_matched', 0)}"
    if tool_name == "ask_board_rag":
        return f"grounded={payload.get('grounded')}, sources={len(payload.get('sources') or [])}"
    if tool_name == "generate_post_draft":
        tags = payload.get("suggested_tags") or []
        return f"title={str(payload.get('title', ''))[:40]}, tags={len(tags)}"
    return f"{tool_name} ok"


def _build_system_instruction(request_type: RequestType) -> str:
    base = (
        "당신은 학습 게시판(AI Board Assistant)의 MCP 기반 AI Agent입니다.\n"
        "반드시 제공된 MCP Tool의 실행 결과만 근거로 한국어로 정확하고 간결하게 답변하세요.\n"
        "공통 규칙:\n"
        "1. 게시판에 없는 정보를 추측하거나 지어내지 마세요.\n"
        "2. 동일한 Tool을 같은 인자로 반복 호출하지 마세요.\n"
        "3. Tool 호출이 실패하거나 오류가 반환되면, 오류 사유를 숨기지 말고 최종 답변에 명확히 반영하세요.\n"
        "4. 게시글을 언급할 때는 `[게시글 #ID: 제목]` 형식을 사용하세요.\n"
    )

    guides: dict[RequestType, str] = {
        "board_qa": (
            "\n[현재 요청 유형: 게시판 질문 답변]\n"
            "- 먼저 `ask_board_rag` 또는 `search_posts`를 호출해 근거 게시글을 찾으세요.\n"
            "- 추가 세부 내용이나 댓글 확인이 필요하면 `get_post`로 상세 조회하세요.\n"
            "- 근거가 부족하면 게시판에 해당 내용이 부족하다고 솔직하게 답하세요."
        ),
        "duplicate_check": (
            "\n[현재 요청 유형: 중복 글 확인 / 작성 전 점검]\n"
            "반드시 아래 순서로 MCP Tool을 활용하세요:\n"
            "1. `search_posts`로 초안과 유사한 기존 게시글을 검색합니다 (query에 핵심 키워드/초안 내용 전달).\n"
            "2. 유사 게시글이 있으면 가장 관련성이 높은 1~2개 게시글에 대해 `get_post`를 호출해 본문과 댓글을 확인합니다.\n"
            "3. `generate_post_draft`를 호출해 기존 게시판 태그를 반영한 개선 제목과 추천 태그를 생성합니다.\n"
            "4. 최종 답변에는 아래 항목을 모두 명확히 포함하세요:\n"
            "   - 중복 가능성 판단 (높음 / 보통 / 낮음 및 이유)\n"
            "   - 관련 게시글 목록 (`[게시글 #ID: 제목]`)\n"
            "   - 새 글 작성 vs 기존 글 댓글 작성 제안\n"
            "   - 개선된 제목 제안\n"
            "   - 추천 태그 목록"
        ),
        "writing_assist": (
            "\n[현재 요청 유형: 글쓰기 보조]\n"
            "- `generate_post_draft`를 호출해 기존 게시판 태그 기준의 제목, 본문 구조, 추천 태그를 생성하세요.\n"
            "- 참고할 만한 기존 글이 있으면 `search_posts`로 함께 찾아 안내할 수 있습니다.\n"
            "- DB에는 저장하지 않고 초안 제안만 제공합니다."
        ),
        "thread_summary": (
            "\n[현재 요청 유형: 게시글·댓글 요약]\n"
            "- 대상 `post_id`가 주어졌으면 바로 `get_post`를 호출해 본문과 댓글 전체를 조회하세요.\n"
            "- `post_id`가 불명확하면 `search_posts`나 `list_posts`로 글을 먼저 찾은 뒤 `get_post`를 호출하세요.\n"
            "- 게시글 핵심 질문/내용, 댓글 논의 흐름, 결론(또는 미해결 쟁점)을 구조적으로 요약하세요."
        ),
        "weekly_report": (
            "\n[현재 요청 유형: 주간 리포트]\n"
            "- 먼저 `search_posts(days=7, top_k=20)` 또는 `list_posts(limit=30)`으로 최근 게시글을 조회하세요.\n"
            "- 최근 7일 글이 적으면 `list_posts(limit=30)`으로 전체 최근 게시글 흐름도 함께 확인해 빈 리포트가 되지 않게 하세요.\n"
            "- 많이 나온 주제/태그 Top 항목, 활발한 게시글(댓글 수 기준), 학습 인사이트를 간결한 주간 리포트로 정리하세요."
        ),
    }
    return base + guides[request_type]


def _build_user_prompt(
    message: str,
    request_type: RequestType,
    context: AgentContext | None,
) -> str:
    parts = [f"[요청 유형 분류]: {REQUEST_TYPE_LABELS[request_type]} ({request_type})"]
    if message.strip():
        parts.append(f"[사용자 요청]\n{message.strip()}")

    if context:
        if context.post_id is not None:
            parts.append(f"[대상 게시글 ID]: {context.post_id}")
        if (context.draft_title or "").strip():
            parts.append(f"[작성 중인 제목 초안]\n{context.draft_title.strip()}")
        if (context.draft_body or "").strip():
            parts.append(f"[작성 중인 본문 초안]\n{context.draft_body.strip()}")
        if context.draft_tags:
            parts.append(f"[입력된 태그]: {', '.join(context.draft_tags)}")

    post_hint = extract_post_id_hint(message, context)
    if post_hint is not None and (not context or context.post_id is None):
        parts.append(f"[감지된 게시글 ID 힌트]: {post_hint}")

    return "\n\n".join(parts)


def _default_fallback_call(
    request_type: RequestType,
    message: str,
    context: AgentContext | None,
) -> tuple[str, dict[str, Any]]:
    draft_title = (context.draft_title or "").strip() if context else ""
    draft_body = (context.draft_body or "").strip() if context else ""
    combined_draft = " ".join(x for x in (draft_title, draft_body, message.strip()) if x).strip()

    if request_type == "duplicate_check":
        return "search_posts", {"query": combined_draft[:500] or message[:500], "top_k": 5, "mode": "hybrid"}
    if request_type == "writing_assist":
        topic = draft_title or message.strip()[:120] or "게시글 초안"
        return "generate_post_draft", {"topic": topic, "post_type": "question"}
    if request_type == "thread_summary":
        post_hint = extract_post_id_hint(message, context)
        if post_hint is not None:
            return "get_post", {"post_id": post_hint}
        return "search_posts", {"query": message.strip()[:300] or "게시글", "top_k": 3, "mode": "hybrid"}
    if request_type == "weekly_report":
        return "list_posts", {"limit": 30}
    return "ask_board_rag", {"question": message.strip() or combined_draft, "top_k": 3, "mode": "hybrid"}


def _collect_sources(
    tool_outputs: list[tuple[str, McpToolOutcome]],
) -> list[dict[str, Any]]:
    by_id: dict[int, dict[str, Any]] = {}

    def _upsert(post_id: int, title: str, score: float | None = None, tags: list[str] | None = None) -> None:
        existing = by_id.get(post_id)
        if existing is None:
            by_id[post_id] = {
                "post_id": post_id,
                "title": title,
                "score": score,
                "tags": tags or [],
            }
            return
        if score is not None and (existing["score"] is None or score > existing["score"]):
            existing["score"] = score
        if tags and not existing.get("tags"):
            existing["tags"] = tags

    for tool_name, outcome in tool_outputs:
        if outcome.is_error or not isinstance(outcome.payload, dict):
            continue
        payload = outcome.payload

        if tool_name == "search_posts":
            for post in payload.get("posts") or []:
                if isinstance(post, dict) and isinstance(post.get("post_id"), int):
                    _upsert(
                        post["post_id"],
                        str(post.get("title") or ""),
                        float(post["score"]) if post.get("score") is not None else None,
                        list(post.get("tags") or []),
                    )
        elif tool_name == "get_post":
            if isinstance(payload.get("id"), int):
                _upsert(
                    payload["id"],
                    str(payload.get("title") or ""),
                    None,
                    list(payload.get("tags") or []),
                )
        elif tool_name == "ask_board_rag":
            if payload.get("grounded"):
                for src in payload.get("sources") or []:
                    if isinstance(src, dict) and isinstance(src.get("post_id"), int):
                        _upsert(
                            src["post_id"],
                            str(src.get("title") or ""),
                            float(src["score"]) if src.get("score") is not None else None,
                        )

    ranked = sorted(
        by_id.values(),
        key=lambda item: (item["score"] is not None, item["score"] or 0.0, -item["post_id"]),
        reverse=True,
    )
    return [
        {
            "post_id": item["post_id"],
            "title": item["title"],
            "score": round(item["score"], 4) if item["score"] is not None else None,
        }
        for item in ranked
    ]


def _normalize_title_for_match(title: str | None) -> str:
    if not title:
        return ""
    cleaned = title.strip()
    if cleaned.startswith("[") and "]" in cleaned[:20]:
        cleaned = cleaned[cleaned.find("]") + 1 :].strip()
    return "".join(ch.lower() for ch in cleaned if ch.isalnum())


def _build_draft_check(
    request_type: RequestType,
    tool_outputs: list[tuple[str, McpToolOutcome]],
    context: AgentContext | None,
) -> dict[str, Any] | None:
    if request_type not in ("duplicate_check", "writing_assist"):
        return None

    search_posts_hits: list[dict[str, Any]] = []
    detailed_posts: dict[int, dict[str, Any]] = {}
    draft_payload: dict[str, Any] | None = None

    for tool_name, outcome in tool_outputs:
        if outcome.is_error or not isinstance(outcome.payload, dict):
            continue
        if tool_name == "search_posts":
            for post in outcome.payload.get("posts") or []:
                if isinstance(post, dict) and isinstance(post.get("post_id"), int):
                    search_posts_hits.append(post)
        elif tool_name == "get_post" and isinstance(outcome.payload.get("id"), int):
            detailed_posts[int(outcome.payload["id"])] = outcome.payload
        elif tool_name == "generate_post_draft":
            draft_payload = outcome.payload

    # Deduplicate candidate posts preserving best similarity score
    related_by_id: dict[int, dict[str, Any]] = {}
    for hit in search_posts_hits:
        pid = int(hit["post_id"])
        existing = related_by_id.get(pid)
        hit_vec = float(hit["vector_score"]) if hit.get("vector_score") is not None else None
        hit_score = float(hit["score"]) if hit.get("score") is not None else None
        existing_rank_val = (
            existing["vector_score"]
            if existing and existing.get("vector_score") is not None
            else (existing.get("score") or 0.0 if existing else -1.0)
        )
        new_rank_val = hit_vec if hit_vec is not None else (hit_score or 0.0)
        if existing is None or new_rank_val > existing_rank_val:
            related_by_id[pid] = {
                "post_id": pid,
                "title": str(hit.get("title") or ""),
                "score": round(hit_score, 4) if hit_score is not None else None,
                "vector_score": round(hit_vec, 4) if hit_vec is not None else None,
                "tags": list(hit.get("tags") or []),
                "comment_count": int(hit.get("comment_count", 0)),
            }

    for pid, detail in detailed_posts.items():
        if pid not in related_by_id:
            related_by_id[pid] = {
                "post_id": pid,
                "title": str(detail.get("title") or ""),
                "score": None,
                "vector_score": None,
                "tags": list(detail.get("tags") or []),
                "comment_count": len(detail.get("comments") or []),
            }

    draft_title_norm = _normalize_title_for_match(context.draft_title if context else None)

    def _is_exact_title(post: dict[str, Any]) -> bool:
        if len(draft_title_norm) < 4:
            return False
        post_norm = _normalize_title_for_match(post.get("title"))
        return bool(post_norm) and post_norm == draft_title_norm

    all_candidates = sorted(
        related_by_id.values(),
        key=lambda item: (
            _is_exact_title(item),
            item["vector_score"] is not None,
            item["vector_score"] if item["vector_score"] is not None else (item["score"] or 0.0),
            item["score"] or 0.0,
        ),
        reverse=True,
    )[:5]

    exact_matches = [p for p in all_candidates if _is_exact_title(p)]
    vec_scores = [p["vector_score"] for p in all_candidates if p["vector_score"] is not None]
    has_vectors = bool(vec_scores)
    top_vector = max(vec_scores, default=0.0)
    top_score = max((p["score"] or 0.0 for p in all_candidates), default=0.0)

    # Option 1 tiering: keep wide 1st-stage recall in reference_posts while surfacing high-precision strong_matches.
    strong_matches: list[dict[str, Any]] = []
    reference_posts: list[dict[str, Any]] = []

    if exact_matches:
        exact_ids = {p["post_id"] for p in exact_matches}
        strong_matches = [p for p in all_candidates if p["post_id"] in exact_ids]
        reference_posts = [p for p in all_candidates if p["post_id"] not in exact_ids]
    elif has_vectors and top_vector >= 0.78:
        gap_limit = 0.09
        for p in all_candidates:
            vec = p["vector_score"]
            if vec is not None and vec >= 0.70 and (top_vector - vec) <= gap_limit:
                strong_matches.append(p)
            else:
                reference_posts.append(p)
    elif not has_vectors and all_candidates:
        # Keyword-only fallback (used in offline/unit tests without vector embeddings)
        for p in all_candidates:
            sc = p["score"] or 0.0
            if top_score > 0 and sc >= max(top_score * 0.6, 1.0):
                strong_matches.append(p)
            else:
                reference_posts.append(p)
    else:
        reference_posts = list(all_candidates)

    if exact_matches or (has_vectors and top_vector >= 0.78) or (not has_vectors and top_score >= 3.0):
        duplicate_risk = "high"
        recommendation = "comment_on_existing"
        lead = strong_matches[0] if strong_matches else all_candidates[0]
        reason = (
            f"유사도가 높은 기존 게시글(#{lead['post_id']} "
            f"'{lead['title']}')이 이미 존재합니다. 기존 글에 댓글로 추가 질문하거나 "
            "기존 글과 다른 구체적인 포인트를 제목에 명시하는 것을 권장합니다."
        )
    elif (has_vectors and top_vector >= 0.66) or (not has_vectors and bool(all_candidates)):
        duplicate_risk = "medium"
        recommendation = "create_new_post"
        lead = (strong_matches or reference_posts)[0]
        reason = (
            f"연관된 기존 게시글(#{lead['post_id']} 등)이 있습니다. "
            "기존 글 내용을 먼저 확인한 뒤, 아직 다뤄지지 않은 세부 질문을 중심으로 새 글을 작성해 보세요."
        )
    else:
        duplicate_risk = "low"
        recommendation = "create_new_post"
        reason = "직접적으로 중복되는 기존 게시글이 확인되지 않아 새 글로 작성하기 적합합니다."

    if strong_matches:
        displayed_related = strong_matches
    elif has_vectors:
        displayed_related = [
            p for p in reference_posts if (p["vector_score"] or 0.0) >= 0.65
        ]
    else:
        displayed_related = reference_posts

    def _serialize_related(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "post_id": p["post_id"],
                "title": p["title"],
                "score": p["score"],
                "tags": p["tags"],
                "comment_count": p["comment_count"],
            }
            for p in posts
        ]

    suggested_title = (
        str(draft_payload.get("title") or "").strip()
        if draft_payload
        else ((context.draft_title or "").strip() if context else "")
    )
    raw_suggested_tags = (
        list(draft_payload.get("suggested_tags") or [])
        if draft_payload
        else list(context.draft_tags or []) if context else []
    )
    if request_type == "duplicate_check" and displayed_related:
        tag_sources = strong_matches if strong_matches else displayed_related[:2]
        top_related_tags: list[str] = []
        seen_lower: set[str] = set()
        for post in tag_sources:
            for tag in post.get("tags") or []:
                key = str(tag).strip().lower()
                if key and key not in seen_lower:
                    seen_lower.add(key)
                    top_related_tags.append(str(tag).strip())
        if not exact_matches:
            for tag in raw_suggested_tags:
                key = str(tag).strip().lower()
                if key and key not in seen_lower and len(top_related_tags) < 5:
                    if key in (suggested_title or "").lower() or any(
                        key == t.lower() for p in displayed_related for t in (p.get("tags") or [])
                    ):
                        seen_lower.add(key)
                        top_related_tags.append(str(tag).strip())
        suggested_tags = top_related_tags[:5] or raw_suggested_tags[:5]
    else:
        suggested_tags = raw_suggested_tags
    body_structure = (
        str(draft_payload.get("body_structure") or "").strip()
        if draft_payload
        else None
    )

    return {
        "duplicate_risk": duplicate_risk,
        "recommendation": recommendation,
        "reason": reason,
        "related_posts": _serialize_related(displayed_related),
        "strong_matches": _serialize_related(strong_matches),
        "reference_posts": _serialize_related(reference_posts),
        "suggested_title": suggested_title or None,
        "suggested_tags": suggested_tags,
        "body_structure": body_structure or None,
    }


def _ensure_error_reflected(
    answer: str,
    traces: list[ToolCallTrace],
) -> str:
    failed = [t for t in traces if t.status == "error" and t.error]
    if not failed:
        return answer
    lowered = answer.lower()
    if any(word in lowered for word in ("오류", "실패", "찾을 수 없", "연결", "불가", "error")):
        return answer
    notes = "\n".join(f"- `{t.tool_name}` 실패 사유: {t.error}" for t in failed)
    return f"{answer}\n\n[도구 실행 오류 참고]\n{notes}".strip()


async def run_agent(
    message: str,
    *,
    context: AgentContext | None = None,
    max_steps: int | None = None,
    board_api_base_url: str | None = None,
    executor: McpToolExecutor | None = None,
    model_client: AgentModelClient | None = None,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Run the MCP-backed Agent loop with guardrails and JSONL execution logging."""
    started = perf_counter()
    log_id = uuid.uuid4().hex[:12]
    resolved_max_steps = (
        max(1, min(max_steps, MAX_ALLOWED_STEPS))
        if max_steps is not None
        else get_default_max_steps()
    )

    request_type = classify_request(message, context)
    system_instruction = _build_system_instruction(request_type)
    user_prompt = _build_user_prompt(message, request_type, context)

    llm = model_client or GeminiModelClient()
    active_executor = executor or create_default_executor(board_api_base_url)

    traces: list[ToolCallTrace] = []
    tool_outputs: list[tuple[str, McpToolOutcome]] = []
    used_tools: list[str] = []
    seen_calls: set[tuple[str, str]] = set()
    had_tool_error = False
    consecutive_blocked_turns = 0
    steps_taken = 0
    final_answer = ""

    contents: list[Any] = [
        types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)])
    ]

    try:
        async with active_executor as mcp_exec:
            tool_specs = await mcp_exec.list_tools()

            async def _execute_single_call(
                step_num: int,
                call_name: str,
                call_args: dict[str, Any],
                call_id: str | None = None,
            ) -> tuple[types.Part, bool]:
                nonlocal had_tool_error
                sig = (call_name, _canonical_args(call_args))
                if sig in seen_calls:
                    block_msg = "동일한 Tool과 인자로 반복 호출이 차단되었습니다."
                    traces.append(
                        ToolCallTrace(
                            step=step_num,
                            tool_name=call_name,
                            arguments=call_args,
                            status="blocked_duplicate",
                            duration_ms=0.0,
                            error=block_msg,
                        )
                    )
                    part = types.Part.from_function_response(
                        name=call_name,
                        id=call_id,
                        response={
                            "blocked": True,
                            "error": (
                                f"{block_msg} 이전 결과를 참고해 다른 Tool을 선택하거나 "
                                "최종 답변을 작성하세요."
                            ),
                        },
                    )
                    return part, True

                seen_calls.add(sig)
                if call_name not in used_tools:
                    used_tools.append(call_name)

                t0 = perf_counter()
                try:
                    outcome = await mcp_exec.call_tool(call_name, call_args)
                except Exception as exc:
                    outcome = McpToolOutcome(
                        is_error=True,
                        payload={"error": str(exc)},
                        raw_text=str(exc),
                    )
                duration_ms = (perf_counter() - t0) * 1000.0
                tool_outputs.append((call_name, outcome))

                if outcome.is_error:
                    had_tool_error = True
                    traces.append(
                        ToolCallTrace(
                            step=step_num,
                            tool_name=call_name,
                            arguments=call_args,
                            status="error",
                            duration_ms=duration_ms,
                            error=outcome.raw_text,
                        )
                    )
                    response_body: dict[str, Any] = {
                        "is_error": True,
                        "error": outcome.raw_text,
                    }
                else:
                    traces.append(
                        ToolCallTrace(
                            step=step_num,
                            tool_name=call_name,
                            arguments=call_args,
                            status="ok",
                            duration_ms=duration_ms,
                            result_summary=_summarize_outcome(call_name, outcome),
                        )
                    )
                    response_body = (
                        outcome.payload
                        if isinstance(outcome.payload, dict)
                        else {"result": outcome.payload}
                    )

                part = types.Part.from_function_response(
                    name=call_name,
                    id=call_id,
                    response=response_body,
                )
                return part, False

            for step in range(1, resolved_max_steps + 1):
                steps_taken = step
                force_tool = step == 1 and len(used_tools) == 0
                turn = await llm.generate(
                    contents=contents,
                    system_instruction=system_instruction,
                    tool_specs=tool_specs,
                    force_tool_call=force_tool,
                )

                if turn.function_calls:
                    if turn.raw_content is not None:
                        contents.append(turn.raw_content)
                    else:
                        contents.append(
                            types.Content(
                                role="model",
                                parts=[
                                    types.Part.from_function_call(
                                        name=fc.name,
                                        args=fc.args,
                                    )
                                    for fc in turn.function_calls
                                ],
                            )
                        )

                    response_parts: list[types.Part] = []
                    blocked_in_turn = 0
                    for fc in turn.function_calls:
                        part, was_blocked = await _execute_single_call(
                            step, fc.name, fc.args, fc.call_id
                        )
                        response_parts.append(part)
                        if was_blocked:
                            blocked_in_turn += 1

                    contents.append(types.Content(role="user", parts=response_parts))

                    if blocked_in_turn == len(turn.function_calls):
                        consecutive_blocked_turns += 1
                        if consecutive_blocked_turns >= 2:
                            break
                    else:
                        consecutive_blocked_turns = 0
                    continue

                # Model produced text directly without calling any tool yet -> enforce min 1 tool call.
                if len(used_tools) == 0:
                    fb_name, fb_args = _default_fallback_call(request_type, message, context)
                    contents.append(
                        types.Content(
                            role="model",
                            parts=[types.Part.from_function_call(name=fb_name, args=fb_args)],
                        )
                    )
                    part, _ = await _execute_single_call(step, fb_name, fb_args)
                    contents.append(types.Content(role="user", parts=[part]))
                    continue

                final_answer = turn.text
                break

            if not final_answer:
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(
                                text=(
                                    "도구 호출 단계가 종료되었습니다. "
                                    "지금까지 확인한 MCP Tool 결과와 오류 내용을 바탕으로 "
                                    "요구된 형식에 맞춰 한국어 최종 답변만 작성해 주세요."
                                )
                            )
                        ],
                    )
                )
                synth_turn = await llm.generate(
                    contents=contents,
                    system_instruction=system_instruction,
                    tool_specs=None,
                    force_tool_call=False,
                )
                final_answer = synth_turn.text or "도구 실행 결과를 바탕으로 답변을 생성하지 못했습니다."

        final_answer = _ensure_error_reflected(final_answer, traces)
        sources = _collect_sources(tool_outputs)
        draft_check = _build_draft_check(request_type, tool_outputs, context)
        duration_ms = round((perf_counter() - started) * 1000.0, 2)

        result: dict[str, Any] = {
            "request_type": request_type,
            "request_type_label": REQUEST_TYPE_LABELS[request_type],
            "answer": final_answer,
            "sources": sources,
            "used_tools": used_tools,
            "tool_calls": [trace.to_dict() for trace in traces],
            "draft_check": draft_check,
            "steps_taken": steps_taken,
            "max_steps": resolved_max_steps,
            "had_tool_error": had_tool_error,
            "log_id": log_id,
        }

        log_agent_run(
            {
                "log_id": log_id,
                "status": "ok",
                "request_type": request_type,
                "user_input": message,
                "context": (
                    {
                        "post_id": context.post_id,
                        "draft_title": context.draft_title,
                        "draft_body": context.draft_body,
                        "draft_tags": context.draft_tags,
                        "requested_type": context.requested_type,
                    }
                    if context
                    else None
                ),
                "steps_taken": steps_taken,
                "max_steps": resolved_max_steps,
                "used_tools": used_tools,
                "tool_calls": result["tool_calls"],
                "sources": sources,
                "had_tool_error": had_tool_error,
                "duration_ms": duration_ms,
                "final_answer": final_answer,
                "error": None,
            },
            log_path=log_path,
        )
        return result

    except Exception as exc:
        duration_ms = round((perf_counter() - started) * 1000.0, 2)
        log_agent_run(
            {
                "log_id": log_id,
                "status": "error",
                "request_type": request_type,
                "user_input": message,
                "steps_taken": steps_taken,
                "max_steps": resolved_max_steps,
                "used_tools": used_tools,
                "tool_calls": [trace.to_dict() for trace in traces],
                "had_tool_error": True,
                "duration_ms": duration_ms,
                "final_answer": "",
                "error": str(exc),
            },
            log_path=log_path,
        )
        raise
