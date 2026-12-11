from app.extensions import db
from app.models import Comment, Post
from app.utils.errors import not_found, bad_request, wrong_password
from app.utils.password import hash_password, verify_password


def _get_alive_comment(comment_id: int) -> Comment:
    """TODO(D1): 삭제 안 된 댓글 조회, 없으면 not_found("댓글")"""
    raise NotImplementedError


def list_comments(post_id: int) -> list[Comment]:
    """최상위 댓글만 반환 (대댓글은 serializer 에서 c.replies 로 붙임)

    TODO(D1):
    - Comment.query.filter_by(post_id=post_id, parent_id=None).order_by(created_at)
    - 삭제된 댓글도 포함해서 반환 (대댓글이 달려 있으면 "삭제된 댓글입니다"로 자리 유지)
    """
    raise NotImplementedError


def create_comment(post_id: int, author_name: str, password: str,
                   content: str, parent_id: int | None = None) -> Comment:
    """TODO(D1):
    1. 입력 검증
    2. 글 존재 확인 (삭제된 글이면 404)
    3. parent_id 가 있으면: 같은 글의 댓글인지, 부모가 이미 대댓글은 아닌지(1단계만 허용) 확인
    4. 생성 → commit
    # TODO(D2): 댓글이 달리면 그 글을 재인덱싱 (글+댓글을 한 문서로 인덱싱하므로)
    # TODO(D3): Agent 가 AI 답변을 달 때도 이 함수를 재사용 (author_name="AI 도우미")
    """
    raise NotImplementedError


def update_comment(comment_id: int, password: str, content: str) -> Comment:
    """TODO(D1): 조회 → 비밀번호 확인 → 수정 → commit"""
    raise NotImplementedError


def delete_comment(comment_id: int, password: str) -> None:
    """TODO(D1): 조회 → 비밀번호 확인 → soft_delete → commit
    (채택된 댓글이면? → 삭제 막기 or 채택 해제 중 정하기)
    """
    raise NotImplementedError


def like_comment(comment_id: int) -> int:
    """TODO(D1): like_count +1 → 최신 값 반환"""
    raise NotImplementedError
