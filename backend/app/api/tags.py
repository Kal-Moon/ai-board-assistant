from flask import Blueprint, request
from app.services import tag_service

bp = Blueprint("tags", __name__)


@bp.get("")
def list_tags():
    """GET /api/tags?limit=20  → 인기 태그 [{name, count}]
    TODO(D1, 선택)
    """
    raise NotImplementedError
