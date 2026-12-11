"""모델 → 응답 dict 변환. (schemas 라이브러리 대신 함수로 간단하게)

규칙
- password_hash 는 절대 포함하지 않는다
- 시간은 .isoformat() 문자열로
- 삭제된 댓글(deleted_at 있음)은 내용 대신 "삭제된 댓글입니다." (대댓글 구조 유지를 위해 자리는 남김)
"""


def category_to_dict(c) -> dict:
    """★ 완성된 예시"""
    return {"category_id": c.category_id, "name": c.name}


def tag_to_dict(t) -> dict:
    # TODO(D1)
    raise NotImplementedError


def post_to_summary(p) -> dict:
    """목록용 (content 제외, 가볍게)
    TODO(D1): post_id, category(dict), author_name, title, view_count, like_count,
              comment_count, tags(list[str]), is_resolved(accepted_comment_id 있으면 True), created_at
    """
    raise NotImplementedError


def post_to_detail(p) -> dict:
    """상세용 = summary + content, updated_at, accepted_comment_id
    TODO(D1): post_to_summary(p) 결과에 필드 추가해서 반환
    """
    raise NotImplementedError


def comment_to_dict(c, include_replies: bool = True) -> dict:
    """TODO(D1): comment_id, post_id, parent_id, author_name, content, like_count,
                 is_deleted, created_at, updated_at, replies(list)
    - 삭제된 댓글: content="삭제된 댓글입니다.", author_name="" 처리
    - include_replies=True 면 c.replies 를 재귀로 변환 (대댓글은 1단계만 허용 권장)
    """
    raise NotImplementedError
