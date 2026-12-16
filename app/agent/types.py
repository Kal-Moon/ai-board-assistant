"""Type definitions and data structures for the board Agent."""

from dataclasses import dataclass, field
from typing import Any, Literal

RequestType = Literal[
    "board_qa",
    "duplicate_check",
    "writing_assist",
    "thread_summary",
    "weekly_report",
]

VALID_REQUEST_TYPES: tuple[RequestType, ...] = (
    "board_qa",
    "duplicate_check",
    "writing_assist",
    "thread_summary",
    "weekly_report",
)

REQUEST_TYPE_LABELS: dict[RequestType, str] = {
    "board_qa": "게시판 질문 답변",
    "duplicate_check": "중복 글 확인 / 작성 전 점검",
    "writing_assist": "글쓰기 보조",
    "thread_summary": "게시글·댓글 요약",
    "weekly_report": "주간 리포트",
}


class AgentConfigError(RuntimeError):
    """Raised when required Agent configuration (e.g. API key) is missing."""


class AgentRuntimeError(RuntimeError):
    """Raised when Agent execution fails unexpectedly."""


@dataclass(slots=True)
class AgentContext:
    """Optional structured context passed alongside a user message."""

    post_id: int | None = None
    draft_title: str | None = None
    draft_body: str | None = None
    draft_tags: list[str] = field(default_factory=list)
    requested_type: RequestType | None = None


@dataclass(slots=True)
class McpToolSpec:
    """Normalized MCP tool metadata returned by list_tools()."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(slots=True)
class McpToolOutcome:
    """Result of executing a single MCP tool."""

    is_error: bool
    payload: Any
    raw_text: str


@dataclass(slots=True)
class ToolCallTrace:
    """Single step trace recorded during Agent execution."""

    step: int
    tool_name: str
    arguments: dict[str, Any]
    status: Literal["ok", "error", "blocked_duplicate"]
    duration_ms: float
    result_summary: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "status": self.status,
            "duration_ms": round(self.duration_ms, 2),
            "result_summary": self.result_summary,
            "error": self.error,
        }
