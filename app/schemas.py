from typing import Literal

from pydantic import BaseModel, Field, field_validator


class CommentCreate(BaseModel):
    author: str = Field(..., min_length=1, max_length=50)
    body: str = Field(..., min_length=1, max_length=2000)

    @field_validator("author", "body")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("공백만 입력할 수 없습니다.")
        return cleaned


class CommentResponse(BaseModel):
    id: int
    author: str
    body: str
    created_at: str


class PostCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    body: str = Field(default="", max_length=10000)
    author: str = Field(..., min_length=1, max_length=50)
    tags: list[str] = Field(default_factory=list)

    @field_validator("title", "author")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("공백만 입력할 수 없습니다.")
        return cleaned

    @field_validator("body")
    @classmethod
    def trim_body(cls, value: str) -> str:
        return value.strip()


class PostUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    body: str = Field(default="", max_length=10000)
    tags: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("공백만 입력할 수 없습니다.")
        return cleaned

    @field_validator("body")
    @classmethod
    def trim_body(cls, value: str) -> str:
        return value.strip()


class PostSummary(BaseModel):
    id: int
    title: str
    body: str
    author: str
    tags: list[str]
    comment_count: int
    created_at: str


class PostDetail(BaseModel):
    id: int
    title: str
    body: str
    author: str
    tags: list[str]
    comments: list[CommentResponse]
    created_at: str


class RagAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=3, ge=1, le=10)
    mode: Literal["hybrid", "vector"] = "hybrid"

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("질문을 입력해 주세요.")
        return cleaned


class RagSource(BaseModel):
    post_id: int
    title: str
    score: float


class RagAskResponse(BaseModel):
    answer: str
    sources: list[RagSource]
    grounded: bool


class PostSearchRequest(BaseModel):
    query: str = Field(default="", max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"
    tag: str | None = Field(default=None, max_length=50)
    days: int | None = Field(default=None, ge=1, le=365)

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        return value.strip()

    @field_validator("tag")
    @classmethod
    def trim_optional_tag(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PostSearchHit(BaseModel):
    post_id: int
    title: str
    author: str
    tags: list[str]
    comment_count: int
    created_at: str
    score: float
    vector_score: float | None = None
    snippet: str


class PostSearchResponse(BaseModel):
    query: str
    mode: Literal["hybrid", "vector", "keyword"]
    tag_filter: str | None = None
    days_filter: int | None = None
    total_matched: int
    posts: list[PostSearchHit]


AgentRequestTypeLiteral = Literal[
    "board_qa",
    "duplicate_check",
    "writing_assist",
    "thread_summary",
    "weekly_report",
]


class AgentRunRequest(BaseModel):
    message: str = Field(default="", max_length=4000)
    post_id: int | None = Field(default=None, ge=1)
    draft_title: str | None = Field(default=None, max_length=200)
    draft_body: str | None = Field(default=None, max_length=10000)
    draft_tags: list[str] = Field(default_factory=list)
    request_type: AgentRequestTypeLiteral | None = None
    max_steps: int = Field(default=5, ge=1, le=10)

    @field_validator("message")
    @classmethod
    def trim_message(cls, value: str) -> str:
        return value.strip()

    @field_validator("draft_title", "draft_body")
    @classmethod
    def trim_optional_draft_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AgentSource(BaseModel):
    post_id: int
    title: str
    score: float | None = None


class AgentToolCallTrace(BaseModel):
    step: int
    tool_name: str
    arguments: dict[str, object]
    status: Literal["ok", "error", "blocked_duplicate"]
    duration_ms: float
    result_summary: str | None = None
    error: str | None = None


class AgentDraftRelatedPost(BaseModel):
    post_id: int
    title: str
    score: float | None = None
    tags: list[str]
    comment_count: int


class AgentDraftCheck(BaseModel):
    duplicate_risk: Literal["high", "medium", "low"]
    recommendation: Literal["comment_on_existing", "create_new_post"]
    reason: str
    related_posts: list[AgentDraftRelatedPost]
    strong_matches: list[AgentDraftRelatedPost] = Field(default_factory=list)
    reference_posts: list[AgentDraftRelatedPost] = Field(default_factory=list)
    suggested_title: str | None = None
    suggested_tags: list[str]
    body_structure: str | None = None


class AgentRunResponse(BaseModel):
    request_type: AgentRequestTypeLiteral
    request_type_label: str
    answer: str
    sources: list[AgentSource]
    used_tools: list[str]
    tool_calls: list[AgentToolCallTrace]
    draft_check: AgentDraftCheck | None = None
    steps_taken: int
    max_steps: int
    had_tool_error: bool
    log_id: str



