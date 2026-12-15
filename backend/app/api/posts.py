from flask import Blueprint, current_app, request
from app.services import post_service
from app.serializers import post_to_summary, post_to_detail
from app.utils.pagination import get_page_args, paginate_response

bp = Blueprint("posts", __name__)


@bp.get("")
def list_posts():
    """
    GET /api/posts?tag=flask&q=검색어&sort=latest&page=1&size=20
    """
    tag = request.args.get("tag")
    q = request.args.get("q")
    sort = request.args.get("sort", "latest")
    page, size = get_page_args()
    posts, total = post_service.list_posts(tag, q, sort, page, size)
    
    return paginate_response([post_to_summary(p) for p in posts], total, page, size)
    


@bp.post("")
def create_post():
    """POST /api/posts
    body: {author_name, password, title, content, tags: ["flask", "cors"]}
    """
    data = request.get_json(silent=True) or {}
    post = post_service.create_post(
        author_name=data.get("author_name"),
        password=data.get("password"),
        title=data.get("title"),
        content=data.get("content"),
        tags=data.get("tags")
    )
    return post_to_detail(post), 201


@bp.get("/similar")
def similar_posts():
    """GET /api/posts/similar?q=질문&tag=pintos&size=5&exclude=12
    글쓰기 화면의 "비슷한 질문" 추천 (RAG 의미 검색)
    - exclude: 수정 중인 자기 글은 결과에서 뺌
    - 검색이 실패해도(API 키 없음 등) 글쓰기는 계속할 수 있게 빈 목록 반환
    """
    q = (request.args.get("q") or "").strip()
    tag = request.args.get("tag") or None
    size = min(request.args.get("size", 5, type=int), 10)
    exclude = request.args.get("exclude", type=int)
    if len(q) < 2:
        return {"items": []}
    try:
        # 맨 위에서 import 하면 키 없는 환경에서 서버가 안 뜸 (genai.Client 초기화)
        from app.ai.rag.retriever import search_similar
        items = search_similar(q, top_k=size + 1, tag=tag)  # exclude 로 하나 빠질 수 있어서 +1
    except Exception:
        current_app.logger.exception("비슷한 질문 검색 실패")
        return {"items": []}
    items = [it for it in items if it["post_id"] != exclude][:size]
    return {"items": items}


@bp.get("/<int:post_id>")
def get_post(post_id):
    """GET /api/posts/<id>?count_view=0
    - 기본: 조회수 +1
    - count_view=0: 조회수 안 올림 (MCP 서버/Agent 가 글을 읽을 때)
    """
    # 쿼리스트링은 항상 문자열 → "0" 과 비교. 값이 없거나 "0" 이 아니면 기존처럼 +1
    count_view = request.args.get("count_view", "1") != "0"
    post = post_service.get_post(post_id=post_id, increase_view=count_view)
    return post_to_detail(post)



@bp.patch("/<int:post_id>")
def update_post(post_id):
    """PATCH /api/posts/<id>
    body: {password, title?, content?, tags?}
    """
    data = request.get_json(silent=True) or {}

    post = post_service.update_post(
        post_id=post_id,
        password=data.get("password"),
        title=data.get("title"),
        content=data.get("content"),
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
