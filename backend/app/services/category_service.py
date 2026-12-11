"""★ 완성된 예시: service 는 이렇게 짧고 단순해도 된다."""
from app.models import Category


def list_categories() -> list[Category]:
    return Category.query.order_by(Category.category_id).all()
