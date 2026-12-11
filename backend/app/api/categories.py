"""★ 완성된 예시: 모든 라우트가 이 정도로 얇아야 한다."""
from flask import Blueprint
from app.services import category_service
from app.serializers import category_to_dict

bp = Blueprint("categories", __name__)


@bp.get("")
def list_categories():
    """GET /api/categories"""
    categories = category_service.list_categories()
    return {"items": [category_to_dict(c) for c in categories]}
