from flask import Blueprint, request
from app.services import post_service
from app.serializers import post_to_summary, post_to_detail
from app.utils.pagination import get_page_args, paginate_response

bp = Blueprint("posts", __name__)


@bp.get("")
def list_posts():
    """GET /api/posts?category_id=1&tag=flask&q=검색어&sort=latest&page=1&size=20

    TODO(D1):
    - request.args.get("category_id", type=int), tag, q, sort(기본 "latest")
    - page, size = get_page_args()
    - posts, total = post_service.list_posts(...)
    - return paginate_response([post_to_summary(p) for p in posts], total, page, size)
    """
    raise NotImplementedError


@bp.post("")
def create_post():
    """POST /api/posts
    body: {category_id, author_name, password, title, content, tags: ["flask", "cors"]}

    TODO(D1): data = request.get_json(silent=True) or {} → service → 201 응답
              return post_to_detail(post), 201
    """
    raise NotImplementedError


@bp.get("/<int:post_id>")
def get_post(post_id):
    """GET /api/posts/<id>  (조회수 +1)
    TODO(D1)
    """
    raise NotImplementedError


@bp.patch("/<int:post_id>")
def update_post(post_id):
    """PATCH /api/posts/<id>
    body: {password, title?, content?, category_id?, tags?}
    TODO(D1)
    """
    raise NotImplementedError


@bp.delete("/<int:post_id>")
def delete_post(post_id):
    """DELETE /api/posts/<id>
    body: {password}
    TODO(D1): 성공 시 return "", 204
    """
    raise NotImplementedError


@bp.post("/<int:post_id>/verify-password")
def verify_password(post_id):
    """POST /api/posts/<id>/verify-password   body: {password}
    수정 페이지 진입 전 비밀번호 확인용. → {"ok": true/false}
    TODO(D1)
    """
    raise NotImplementedError


@bp.post("/<int:post_id>/like")
def like_post(post_id):
    """POST /api/posts/<id>/like  → {"like_count": n}
    TODO(D1)
    """
    raise NotImplementedError


@bp.post("/<int:post_id>/accept")
def accept_comment(post_id):
    """POST /api/posts/<id>/accept
    body: {comment_id, password}   (password = 글 비밀번호)
    TODO(D1)
    """
    raise NotImplementedError
