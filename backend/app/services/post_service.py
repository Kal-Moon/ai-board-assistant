from app.extensions import db
from app.models import Post, Comment, Tag
from app.utils.errors import not_found, bad_request, wrong_password
from app.utils.password import hash_password, verify_password
from . import tag_service


# ---------- 내부 헬퍼 ----------

def _get_alive_post(post_id: int) -> Post:
    """삭제되지 않은 글 조회, 없으면 404

    TODO(D1): Post.query.filter_by(post_id=post_id, deleted_at=None).first()
              없으면 raise not_found("게시글")
    """
    raise NotImplementedError


def _check_password(post: Post, password: str):
    """TODO(D1): verify_password 실패 시 raise wrong_password()"""
    raise NotImplementedError


# ---------- 조회 ----------

def list_posts(category_id: int | None, tag: str | None, q: str | None,
               sort: str, page: int, size: int) -> tuple[list[Post], int]:
    """게시글 목록 → (posts, total)

    TODO(D1):
    1. 기본 쿼리: deleted_at IS NULL
    2. category_id 있으면 필터
    3. tag 있으면 Post.tags.any(Tag.name == tag)
    4. q 있으면 title 또는 content LIKE 검색 (db.or_)
       → D2 에서 RAG 의미 검색으로 확장할 자리
    5. sort: "latest"(기본, created_at desc) | "views" | "likes"
    6. total = query.count(), 그다음 offset((page-1)*size).limit(size)
    """
    raise NotImplementedError


def get_post(post_id: int, increase_view: bool = True) -> Post:
    """상세 조회. increase_view=True 면 조회수 +1

    TODO(D1):
    - _get_alive_post
    - 조회수 증가: post.view_count = Post.view_count + 1  (동시 요청에도 안전한 방식)
      → commit 후 db.session.refresh(post)
    - Agent/MCP 에서 호출할 땐 increase_view=False 로 쓰게 됨
    """
    raise NotImplementedError


# ---------- 작성/수정/삭제 ----------

def create_post(category_id: int, author_name: str, password: str,
                title: str, content: str, tags: list[str] | None = None) -> Post:
    """TODO(D1):
    1. 입력 검증 (빈 값, 길이: title<=200, author_name<=50, password 최소 4자 등) → bad_request
    2. category 존재 확인
    3. Post 생성 (password_hash=hash_password(password))
    4. post.tags = tag_service.get_or_create_tags(tags or [])
    5. db.session.add → commit → return post
    # TODO(D2): 저장 후 RAG 인덱싱 호출 (ai.rag.indexer.index_post(post.post_id))
    """
    raise NotImplementedError


def update_post(post_id: int, password: str, title: str | None = None,
                content: str | None = None, category_id: int | None = None,
                tags: list[str] | None = None) -> Post:
    """TODO(D1): _get_alive_post → _check_password → 넘어온 값만 수정 → commit
    # TODO(D2): 재인덱싱
    """
    raise NotImplementedError


def delete_post(post_id: int, password: str) -> None:
    """TODO(D1): _get_alive_post → _check_password → post.soft_delete() → commit
    # TODO(D2): 벡터 DB 에서도 삭제
    """
    raise NotImplementedError


def verify_post_password(post_id: int, password: str) -> bool:
    """수정 화면 진입 전에 비밀번호만 먼저 확인할 때 사용
    TODO(D1)
    """
    raise NotImplementedError


# ---------- 좋아요 / 채택 ----------

def like_post(post_id: int) -> int:
    """좋아요 +1 후 최신 like_count 반환 (비로그인이라 중복 방지는 생략 or 프론트 localStorage)
    TODO(D1)
    """
    raise NotImplementedError


def accept_comment(post_id: int, comment_id: int, password: str) -> Post:
    """글 작성자가 댓글을 채택 (글 비밀번호로 확인)

    TODO(D1):
    1. _get_alive_post → _check_password
    2. 댓글이 존재하고, 삭제되지 않았고, 이 글(post_id)의 댓글인지 확인
    3. post.accepted_comment_id = comment_id → commit
    # 채택된 답변은 D2 RAG 에서 가장 신뢰도 높은 데이터로 활용
    """
    raise NotImplementedError
