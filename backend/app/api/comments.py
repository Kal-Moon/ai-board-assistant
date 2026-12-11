from flask import Blueprint, request
from app.services import comment_service
from app.serializers import comment_to_dict

bp = Blueprint("comments", __name__)


@bp.get("/posts/<int:post_id>/comments")
def list_comments(post_id):
    """GET /api/posts/<id>/comments  → {"items": [댓글(+replies)]}
    """
    comments = comment_service.list_comments(post_id=post_id)
    return {"items" : [comment_to_dict(p) for p in comments]}


@bp.post("/posts/<int:post_id>/comments")
def create_comment(post_id):
    """POST /api/posts/<id>/comments
    body: {author_name, password, content, parent_id?}
    """
    data = request.get_json(silent=True) or {}

    comment = comment_service.create_comment(
        post_id=post_id,
        author_name=data.get("author_name"),
        password=data.get("password"),
        content=data.get("content"),
        parent_id=data.get("parent_id")
    )
    return comment_to_dict(comment), 201


@bp.patch("/comments/<int:comment_id>")
def update_comment(comment_id):
    """PATCH /api/comments/<id>   body: {password, content}
    """
    data = request.get_json(silent=True) or {}

    comment = comment_service.update_comment(
        comment_id=comment_id,
        password=data.get("password"),
        content=data.get("content")
    )

    return comment_to_dict(comment)


@bp.delete("/comments/<int:comment_id>")
def delete_comment(comment_id):
    """DELETE /api/comments/<id>   body: {password}
    """
    data = request.get_json(silent=True) or {}
    comment_service.delete_comment(
        comment_id=comment_id,
        password=data.get("password")
    )
    return "", 204


@bp.post("/comments/<int:comment_id>/like")
def like_comment(comment_id):
    """POST /api/comments/<id>/like  → {"like_count": n}
    """
    like_count = comment_service.like_comment(
        comment_id=comment_id
    )
    return {"like_count" : like_count}
