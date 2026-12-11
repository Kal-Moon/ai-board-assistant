from flask import Blueprint, request
from app.services import comment_service
from app.serializers import comment_to_dict

bp = Blueprint("comments", __name__)


@bp.get("/posts/<int:post_id>/comments")
def list_comments(post_id):
    """GET /api/posts/<id>/comments  → {"items": [댓글(+replies)]}
    TODO(D1)
    """
    raise NotImplementedError


@bp.post("/posts/<int:post_id>/comments")
def create_comment(post_id):
    """POST /api/posts/<id>/comments
    body: {author_name, password, content, parent_id?}
    TODO(D1): → 201
    """
    raise NotImplementedError


@bp.patch("/comments/<int:comment_id>")
def update_comment(comment_id):
    """PATCH /api/comments/<id>   body: {password, content}
    TODO(D1)
    """
    raise NotImplementedError


@bp.delete("/comments/<int:comment_id>")
def delete_comment(comment_id):
    """DELETE /api/comments/<id>   body: {password}
    TODO(D1): → 204
    """
    raise NotImplementedError


@bp.post("/comments/<int:comment_id>/like")
def like_comment(comment_id):
    """POST /api/comments/<id>/like  → {"like_count": n}
    TODO(D1)
    """
    raise NotImplementedError
