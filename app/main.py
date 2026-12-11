from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import create_comment, create_post, get_post, init_db, list_posts
from app.schemas import CommentCreate, CommentResponse, PostCreate, PostDetail, PostSummary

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
    return create_post(
        title=payload.title,
        body=payload.body,
        author=payload.author,
        tags=payload.tags,
    )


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
    return comment
