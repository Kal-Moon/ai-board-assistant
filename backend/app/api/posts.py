from flask import Blueprint, request
from app.services import post_service
from app.serializers import post_to_summary, post_to_detail
from app.utils.pagination import get_page_args, paginate_response

bp = Blueprint("posts", __name__)


@bp.get("")
def list_posts():
    """
    GET /api/posts?category_id=1&tag=flask&q=검색어&sort=latest&page=1&size=20
    """
    category_id = request.args.get("category_id", type=int)
    tag = request.args.get("tag")
    q = request.args.get("q")
    sort = request.args.get("sort", "latest")
    page, size = get_page_args()
    posts, total = post_service.list_posts(category_id, tag, q, sort, page, size)
    
    return paginate_response([post_to_summary(p) for p in posts], total, page, size)
    


@bp.post("")
def create_post():
    """POST /api/posts
    body: {category_id, author_name, password, title, content, tags: ["flask", "cors"]}
    """
    data = request.get_json(silent=True) or {}
    post = post_service.create_post(
        category_id=data.get("category_id"),
        author_name=data.get("author_name"),
        password=data.get("password"),
        title=data.get("title"),
        content=data.get("content"),
        tags=data.get("tags")
    )
    return post_to_detail(post), 201


@bp.get("/<int:post_id>")
def get_post(post_id):
    """GET /api/posts/<id>  (조회수 +1)
    """
    post = post_service.get_post(post_id=post_id)
    return post_to_detail(post)



@bp.patch("/<int:post_id>")
def update_post(post_id):
    """PATCH /api/posts/<id>
    body: {password, title?, content?, category_id?, tags?}
    """
    data = request.get_json(silent=True) or {}

    post = post_service.update_post(
        post_id=post_id,
        password=data.get("password"),
        title=data.get("title"),
        content=data.get("content"),
        category_id=data.get("category_id"),
        tags=data.get("tags"),
    )
    return post_to_detail(post)


@bp.delete("/<int:post_id>")
def delete_post(post_id):
    """DELETE /api/posts/<id>
    body: {password}
    """
    data = request.get_json(silent=True) or {}

    post_service.delete_post(
        post_id=post_id,
        password=data.get("password")
    )
    return "", 204


@bp.post("/<int:post_id>/verify-password")
def verify_password(post_id):
    """POST /api/posts/<id>/verify-password   body: {password}
    수정 페이지 진입 전 비밀번호 확인용. → {"ok": true/false}
    """
    data = request.get_json(silent=True) or {}

    is_valid = post_service.verify_post_password(
        post_id=post_id,
        password=data.get("password")
    )
    
    return {"ok" : is_valid}



@bp.post("/<int:post_id>/like")
def like_post(post_id):
    """POST /api/posts/<id>/like  → {"like_count": n}
    """
    like_count = post_service.like_post(post_id)

    return {"like_count" : like_count}


@bp.post("/<int:post_id>/accept")
def accept_comment(post_id):
    """POST /api/posts/<id>/accept
    body: {comment_id, password}   (password = 글 비밀번호)
    """
    data = request.get_json(silent=True) or {}
    post = post_service.accept_comment(
        post_id=post_id,
        comment_id=data.get("comment_id"),
        password=data.get("password")
    )
    return post_to_detail(post)
