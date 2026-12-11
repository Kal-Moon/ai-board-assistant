from flask import Blueprint, request
from app.services import tag_service

bp = Blueprint("tags", __name__)


@bp.get("")
def list_tags():
    """GET /api/tags?limit=20  → 인기 태그 [{name, count}]
    """
    limit = request.args.get("limit", 20, type=int)

    tags = tag_service.list_popular_tags(limit=limit)
    return {"items": tags}

