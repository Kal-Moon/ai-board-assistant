from app.extensions import db
from app.models import Post, Comment, Tag
from app.utils.errors import not_found, bad_request, wrong_password
from app.utils.password import hash_password, verify_password
from app.utils.validation import require_text, require_password
from . import tag_service
from .search_sync import sync_post

MAX_TITLE_LEN = 200
MAX_AUTHOR_LEN = 50


# ---------- 내부 헬퍼 ----------

def _get_alive_post(post_id: int) -> Post:
    """
    삭제되지 않은 글 조회, 없으면 404
    """
    post = Post.query.filter_by(post_id=post_id, deleted_at=None).first()
    if post is None:
        raise not_found("게시글")
    return post


def _check_password(post: Post, password: str):
    """
    비밀번호 검증: DB 에 저장된 해시와 입력값 비교
    """
    if not verify_password(post.password_hash, password):
        raise wrong_password()


def _increase(post: Post, column_name: str) -> None:
    """조회수/좋아요 +1 을 DB 에서 계산 (UPDATE ... SET col = col + 1)

    updated_at 은 onupdate 로 자동 갱신되는데, 조회/좋아요는 "글 수정"이 아니므로
    updated_at = updated_at 으로 명시해서 원래 값을 유지한다.
    """
    setattr(post, column_name, getattr(Post, column_name) + 1)
    post.updated_at = Post.updated_at
    db.session.commit()
    db.session.refresh(post)  # SQL 식 대신 실제 숫자로 다시 읽기


# ---------- 조회 ----------

def list_posts(tag: str | None, q: str | None,
               sort: str, page: int, size: int) -> tuple[list[Post], int]:
    """게시글 목록 → (posts, total)

    q 검색은 D2 에서 RAG 의미 검색으로 확장할 자리
    """
    # 1. 삭제 안 된 글만
    query = Post.query.filter(Post.deleted_at.is_(None))

    # 2. 태그 필터: post_tags 를 거쳐 "이름이 tag 인 태그가 하나라도 있는 글"
    #    (태그는 소문자로 저장되므로 검색어도 소문자로)
    if tag:
        query = query.filter(Post.tags.any(Tag.name == tag.strip().lower()))

    # 3. 제목 또는 본문 검색 (값은 바인딩되므로 SQL 인젝션 걱정 없음)
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(Post.title.ilike(like), Post.content.ilike(like)))

    # 4. 정렬 (알 수 없는 값은 최신순). post_id 는 동점일 때 순서 고정용
    order_map = {
        "latest": Post.created_at.desc(),
        "views": Post.view_count.desc(),
        "likes": Post.like_count.desc(),
    }
    query = query.order_by(order_map.get(sort, Post.created_at.desc()), Post.post_id.desc())

    # 5. 전체 개수 → 해당 페이지만
    total = query.count()
    posts = query.offset((page - 1) * size).limit(size).all()
    return posts, total


def get_post(post_id: int, increase_view: bool = True) -> Post:
    """상세 조회. increase_view=True 면 조회수 +1
    Agent/MCP 에서 호출할 땐 increase_view=False 로 쓴다
    """
    post = _get_alive_post(post_id)
    if increase_view:
        _increase(post, "view_count")
    return post


# ---------- 작성/수정/삭제 ----------

def create_post(author_name: str, password: str,
                title: str, content: str, tags: list[str] | None = None) -> Post:
    """
    검증 → 생성 → 태그 연결 → commit
    """
    author_name = require_text(author_name, "작성자", MAX_AUTHOR_LEN)
    password = require_password(password)
    title = require_text(title, "제목", MAX_TITLE_LEN)
    content = require_text(content, "내용")

    post = Post(
        author_name=author_name,
        password_hash=hash_password(password),
        title=title,
        content=content,
    )
    post.tags = tag_service.get_or_create_tags(tags or [])
    db.session.add(post)
    db.session.commit()  # 새 태그도 글과 함께 한 번에 저장
    sync_post(post.post_id)
    return post


def update_post(post_id: int, password: str, title: str | None = None,
                content: str | None = None,
                tags: list[str] | None = None) -> Post:
    """_get_alive_post → _check_password → 넘어온 값(None 이 아닌 것)만 수정 → commit
    tags=[] 를 넘기면 태그를 전부 지운다 (None 이면 그대로)
    """
    post = _get_alive_post(post_id)
    _check_password(post, password)

    if title is not None:
        post.title = require_text(title, "제목", MAX_TITLE_LEN)
    if content is not None:
        post.content = require_text(content, "내용")
    if tags is not None:
        post.tags = tag_service.get_or_create_tags(tags)

    db.session.commit()
    sync_post(post.post_id)
    return post


def delete_post(post_id: int, password: str) -> None:
    """_get_alive_post → _check_password → post.soft_delete() → commit
    """
    post = _get_alive_post(post_id)
    _check_password(post, password)
    post.soft_delete()
    db.session.commit()
    sync_post(post_id)  # 검색 결과에서 빠지도록 청크 삭제


def verify_post_password(post_id: int, password: str) -> bool:
    """수정 화면 진입 전에 비밀번호만 먼저 확인할 때 사용"""
    post = _get_alive_post(post_id)
    return verify_password(post.password_hash, password)


# ---------- 좋아요 / 채택 ----------

def like_post(post_id: int) -> int:
    """좋아요 +1 후 최신 like_count 반환 (비로그인이라 중복 방지는 프론트 localStorage 로)"""
    post = _get_alive_post(post_id)
    _increase(post, "like_count")
    return post.like_count


def accept_comment(post_id: int, comment_id: int, password: str) -> Post:
    """글 작성자가 댓글을 채택 (글 비밀번호로 확인)
    다시 채택하면 새 댓글로 바뀐다.
    """
    post = _get_alive_post(post_id)
    _check_password(post, password)

    comment = Comment.query.filter_by(comment_id=comment_id, deleted_at=None).first()
    if comment is None:
        raise not_found("댓글")
    if comment.post_id != post_id:
        raise bad_request("이 게시글의 댓글만 채택할 수 있습니다.")

    post.accepted_comment_id = comment_id
    db.session.commit()
    sync_post(post_id)  # 채택 답변이 답변 청크 맨 앞으로
    return post
