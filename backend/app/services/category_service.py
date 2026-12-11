from app.models import Category


def list_categories() -> list[Category]:
    return Category.query.order_by(Category.category_id).all()
