"""모델 → 응답 dict 변환. (schemas 라이브러리 대신 함수로 간단하게)

규칙
- password_hash 는 절대 포함하지 않는다
- 시간은 .isoformat() 문자열로
- 삭제된 댓글(deleted_at 있음)은 내용 대신 "삭제된 댓글입니다." (대댓글 구조 유지를 위해 자리는 남김)
"""


def category_to_dict(c) -> dict:

    return {"category_id": c.category_id, "name": c.name}


def tag_to_dict(t) -> dict:

    return {"tag_id" : t.tag_id, "name" : t.name}
    


def post_to_summary(p) -> dict:
    """목록용 (content 제외, 가볍게)
    post_id, category(dict), author_name, title, view_count, like_count,
    comment_count, tags(list[str]), is_resolved(accepted_comment_id 있으면 True), created_at
    """
    return {
        "post_id" : p.post_id,
        "category" : category_to_dict(p.category),
        "author_name" : p.author_name,
        "title" : p.title,
        "view_count" : p.view_count,
        "like_count" : p.like_count,
        "comment_count" : sum(1 for c in p.comments if not c.is_deleted),
        "tags" : [t.name for t in p.tags],
        "is_resolved" : p.accepted_comment_id is not None,
        "created_at" : p.created_at.isoformat()
    }


def post_to_detail(p) -> dict:
    """상세용 = summary + content, updated_at, accepted_comment_id
    post_to_summary(p) 결과에 필드 추가해서 반환
    """
    result = post_to_summary(p)
    add_result = {
        "content" : p.content,
        "updated_at" : p.updated_at.isoformat(),
        "accepted_comment_id" : p.accepted_comment_id
    }
    result = {**result, **add_result}
    return result


def comment_to_dict(c, include_replies: bool = True) -> dict:
    """
    comment_id, post_id, parent_id, author_name, content, like_count,
    is_deleted, created_at, updated_at, replies(list)
    - 삭제된 댓글: content="삭제된 댓글입니다.", author_name="" 처리
    - include_replies=True 면 c.replies 를 재귀로 변환 (대댓글은 1단계만 허용 권장)
    """

    return{
        "comment_id" : c.comment_id,
        "post_id" : c.post_id,
        "parent_id" : c.parent_id,
        "author_name" : "" if c.is_deleted else c.author_name,
        "content" : "삭제된 댓글입니다." if c.is_deleted else c.content,
        "like_count" : c.like_count,
        "is_deleted" : c.is_deleted,
        "created_at" : c.created_at.isoformat(),
        "updated_at" : c.updated_at.isoformat(),
        "replies" : [comment_to_dict(r, include_replies = False) for r in c.replies] if include_replies else []
    }

