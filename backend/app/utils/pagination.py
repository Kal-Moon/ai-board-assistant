"""쿼리스트링 페이지 파라미터 처리. (완성)"""
from flask import request

DEFAULT_SIZE = 20
MAX_SIZE = 100


def get_page_args() -> tuple[int, int]:
    """?page=1&size=20 → (page, size). 이상한 값이면 기본값."""
    try:
        page = max(int(request.args.get("page", 1)), 1)
        size = min(max(int(request.args.get("size", DEFAULT_SIZE)), 1), MAX_SIZE)
    except ValueError:
        page, size = 1, DEFAULT_SIZE
    return page, size


def paginate_response(items: list, total: int, page: int, size: int) -> dict:
    return {
        "items": items,
        "total": total,
        "page": page,
        "size": size,
        "total_pages": (total + size - 1) // size,
    }
