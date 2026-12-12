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

