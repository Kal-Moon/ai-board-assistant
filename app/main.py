from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agent import AgentConfigError, AgentContext, AgentRuntimeError, run_agent
from app.database import (
    create_comment,
    create_post,
    delete_post,
    get_post,
    init_db,
    list_posts,
    update_post,
)
from app.rag import (
    RagConfigError,
    RagRuntimeError,
    ask_rag,
    search_similar_posts,
    try_sync_post_index,
)
from app.schemas import (
    AgentRunRequest,
    AgentRunResponse,
    CommentCreate,
    CommentResponse,
    PostCreate,
    PostDetail,
    PostSearchRequest,
    PostSearchResponse,
    PostSummary,
    PostUpdate,
    RagAskRequest,
    RagAskResponse,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI Board Assistant", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/posts", response_model=list[PostSummary])
def api_list_posts():
    return list_posts()


@app.get("/api/posts/{post_id}", response_model=PostDetail)
def api_get_post(post_id: int):
    post = get_post(post_id)
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="게시글을 찾을 수 없습니다.",
        )
    return post


@app.post("/api/posts", response_model=PostDetail, status_code=status.HTTP_201_CREATED)
def api_create_post(payload: PostCreate):
    post = create_post(
        title=payload.title,
        body=payload.body,
        author=payload.author,
        tags=payload.tags,
    )
    try_sync_post_index(post["id"])
    return post


@app.put("/api/posts/{post_id}", response_model=PostDetail)
def api_update_post(post_id: int, payload: PostUpdate):
    post = update_post(
        post_id=post_id,
        title=payload.title,
        body=payload.body,
        tags=payload.tags,
    )
    if post is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="게시글을 찾을 수 없습니다.",
        )
    try_sync_post_index(post_id)
    return post


@app.delete("/api/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
def api_delete_post(post_id: int):
    deleted = delete_post(post_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="게시글을 찾을 수 없습니다.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/api/posts/{post_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_create_comment(post_id: int, payload: CommentCreate):
    comment = create_comment(
        post_id=post_id,
        author=payload.author,
        body=payload.body,
    )
    if comment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="게시글을 찾을 수 없습니다.",
        )
    try_sync_post_index(post_id)
    return comment


@app.post("/api/rag/ask", response_model=RagAskResponse)
def api_rag_ask(payload: RagAskRequest):
    try:
        return ask_rag(question=payload.question, top_k=payload.top_k, mode=payload.mode)
    except RagConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except RagRuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@app.post("/api/posts/search", response_model=PostSearchResponse)
def api_search_posts(payload: PostSearchRequest):
    if not payload.query and payload.tag is None and payload.days is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="query, tag, days 중 최소 하나 이상의 검색 조건을 입력해 주세요.",
        )
    try:
        return search_similar_posts(
            query=payload.query,
            top_k=payload.top_k,
            mode=payload.mode,
            tag=payload.tag,
            days=payload.days,
        )
    except RagConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except RagRuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@app.post("/api/agent/run", response_model=AgentRunResponse)
async def api_agent_run(payload: AgentRunRequest, request: Request):
    if (
        not payload.message
        and payload.post_id is None
        and not payload.draft_title
        and not payload.draft_body
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="요청 메시지 또는 점검할 초안/게시글 정보를 입력해 주세요.",
        )

    context = AgentContext(
        post_id=payload.post_id,
        draft_title=payload.draft_title,
        draft_body=payload.draft_body,
        draft_tags=payload.draft_tags,
        requested_type=payload.request_type,
    )
    base_url = str(request.base_url).rstrip("/")
    resolved_base_url = (
        base_url if base_url.startswith(("http://127.0.0.1", "http://localhost")) else None
    )

    try:
        return await run_agent(
            message=payload.message,
            context=context,
            max_steps=payload.max_steps,
            board_api_base_url=resolved_base_url,
        )
    except AgentConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except AgentRuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc



