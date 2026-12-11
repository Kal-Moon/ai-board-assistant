"""웹 층: 화면 4개와 API 4개. 실행: python -m app.main (먼저 python -m app.seed)"""
from flask import Flask, request
from werkzeug.exceptions import HTTPException

import app
from app import database, schemas
from app.schemas import ApiError

HTTP_ERRORS = {
    404: ("NOT_FOUND", "없는 API 경로입니다"),
    405: ("METHOD_NOT_ALLOWED", "지원하지 않는 요청 방식입니다"),
    413: ("PAYLOAD_TOO_LARGE", "요청 본문이 너무 큽니다"),
    500: ("INTERNAL_ERROR", "서버 내부 오류입니다"),
}


def post_not_found(post_id):
    return ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")


def create_app():
    web = Flask(__name__)
    web.config["MAX_CONTENT_LENGTH"] = app.MAX_CONTENT_LENGTH
    database.init_schema()

    # 화면 4개는 같은 HTML을 주고, 스크립트가 주소를 보고 한 화면만 보여 준다
    @web.get("/")
    @web.get("/posts/new")
    @web.get("/posts/<int:post_id>")
    @web.get("/assistant")
    def page(post_id=None):
        return web.send_static_file("index.html")

    @web.get("/api/posts")
    def list_posts():
        return {"posts": database.list_posts()}

    @web.get("/api/posts/<int:post_id>")
    def get_post(post_id):
        post = database.get_post(post_id)
        if post is None:
            raise post_not_found(post_id)
        return post

    @web.post("/api/posts")
    def create_post():
        post_id = database.create_post(*schemas.new_post(request.get_json(silent=True)))
        return {"post": database.get_post(post_id)}, 201

    @web.post("/api/posts/<int:post_id>/comments")
    def add_comment(post_id):
        comment = database.add_comment(post_id, *schemas.new_comment(request.get_json(silent=True)))
        if comment is None:
            raise post_not_found(post_id)
        return {"comment": comment}, 201

    @web.errorhandler(ApiError)
    def api_error(e):
        return e.body(), e.status

    @web.errorhandler(HTTPException)
    def http_error(e):
        if not request.path.startswith("/api/"):
            return e
        code, message = HTTP_ERRORS.get(e.code, ("HTTP_ERROR", e.description))
        return ApiError(e.code, code, message).body(), e.code

    return web


if __name__ == "__main__":
    create_app().run(port=app.PORT)
