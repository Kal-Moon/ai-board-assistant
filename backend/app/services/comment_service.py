from app.extensions import db
from app.models import Comment, Post
from app.utils.errors import not_found, bad_request, wrong_password
from app.utils.password import hash_password, verify_password
from app.utils.validation import require_text, require_password
from .search_sync import sync_post

MAX_AUTHOR_LEN = 50
MAX_CONTENT_LEN = 5000


# ---------- 내부 헬퍼 ----------

def _get_alive_comment(comment_id: int) -> Comment:
    """삭제 안 된 댓글 조회, 없으면 404"""
    comment = Comment.query.filter_by(comment_id=comment_id, deleted_at=None).first()
    if comment is None:
        raise not_found("댓글")
    return comment


def _get_alive_post(post_id: int) -> Post:
    post = Post.query.filter_by(post_id=post_id, deleted_at=None).first()
    if post is None:
        raise not_found("게시글")
    return post


def _check_password(comment: Comment, password: str):
    if not verify_password(comment.password_hash, password):
        raise wrong_password()


# ---------- 조회 ----------

def list_comments(post_id: int) -> list[Comment]:
    """최상위 댓글만 반환 (대댓글은 serializer 에서 c.replies 로 붙임)

    - 삭제된 댓글도 포함 (대댓글이 달려 있으면 "삭제된 댓글입니다"로 자리 유지)
    """
    _get_alive_post(post_id)  # 삭제된 글의 댓글 목록은 404
    return (
        Comment.query
        .filter_by(post_id=post_id, parent_id=None)
        .order_by(Comment.created_at, Comment.comment_id)
        .all()
    )


# ---------- 작성/수정/삭제 ----------

def create_comment(post_id: int, author_name: str, password: str,
                   content: str, parent_id: int | None = None) -> Comment:
    """1. 입력 검증
    2. 글 존재 확인 (삭제된 글이면 404)
    3. parent_id 가 있으면: 같은 글의 댓글인지, 부모가 이미 대댓글은 아닌지(1단계만 허용) 확인
    4. 생성 → commit
    """
    author_name = require_text(author_name, "작성자", MAX_AUTHOR_LEN)
    password = require_password(password)
    content = require_text(content, "내용", MAX_CONTENT_LEN)

    _get_alive_post(post_id)

    if parent_id is not None:
        parent = _get_alive_comment(parent_id)  # 삭제된 댓글에는 답글 불가
        if parent.post_id != post_id:
            raise bad_request("다른 게시글의 댓글에는 답글을 달 수 없습니다.")
        if parent.parent_id is not None:
            raise bad_request("대댓글에는 답글을 달 수 없습니다.")

    comment = Comment(
        post_id=post_id,
        parent_id=parent_id,
        author_name=author_name,
        password_hash=hash_password(password),
        content=content,
    )
    db.session.add(comment)
    db.session.commit()
    sync_post(post_id)  # 답변 청크에 새 댓글 반영
    return comment


def update_comment(comment_id: int, password: str, content: str) -> Comment:
    """조회 → 비밀번호 확인 → 수정 → commit"""
    comment = _get_alive_comment(comment_id)
    _check_password(comment, password)
    comment.content = require_text(content, "내용", MAX_CONTENT_LEN)
    db.session.commit()
    sync_post(comment.post_id)
    return comment


def delete_comment(comment_id: int, password: str) -> None:
    """조회 → 비밀번호 확인 → soft_delete → commit

    채택된 댓글은 삭제할 수 없다 (질문자가 고른 답이 사라지지 않도록,
    D2 RAG 에서도 가장 신뢰도 높은 데이터로 쓰기 때문)
    """
    comment = _get_alive_comment(comment_id)
    _check_password(comment, password)

    is_accepted = Post.query.filter_by(accepted_comment_id=comment_id).first() is not None
    if is_accepted:
        raise bad_request("채택된 댓글은 삭제할 수 없습니다.")

    comment.soft_delete()
    db.session.commit()
    sync_post(comment.post_id)


# ---------- 좋아요 ----------

def like_comment(comment_id: int) -> int:
    """like_count +1 → 최신 값 반환"""
    comment = _get_alive_comment(comment_id)
    comment.like_count = Comment.like_count + 1   # UPDATE ... SET like_count = like_count + 1
    comment.updated_at = Comment.updated_at       # 좋아요는 "수정"이 아니므로 updated_at 유지
    db.session.commit()
    db.session.refresh(comment)
    return comment.like_count
