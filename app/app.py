"""Flask 앱 조립: 설정, 블루프린트 등록, 공통 오류 처리."""

import os
import secrets
from datetime import timedelta

from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

import config
import db
from llm import LLMError
from rag import IndexNotReady
from routes import ApiError, agent_bp, pages_bp, posts_bp, rag_bp

HTTP_ERRORS = {
    400: ("INVALID_INPUT", "잘못된 요청입니다."),
    404: ("NOT_FOUND", "요청한 대상을 찾을 수 없습니다."),
    405: ("METHOD_NOT_ALLOWED", "허용되지 않은 요청 방식입니다."),
    415: ("INVALID_INPUT", "JSON 형식의 요청 본문이 필요합니다."),
}


def _error(code, message, status):
    return jsonify({"error": {"code": code, "message": message}}), status


def _secret_key():
    if config.SECRET_KEY:
        return config.SECRET_KEY
    path = config.SECRET_KEY_PATH
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def create_app(database_path=None):
    app = Flask(__name__)
    app.config["DATABASE_PATH"] = str(database_path or config.DATABASE_PATH)
    app.json.ensure_ascii = False
    app.config.update(
        SECRET_KEY=_secret_key(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=config.SESSION_COOKIE_SECURE,
        # 정적 파일은 주소에 수정 시각(v=)이 붙으므로 오래 캐시해도 수정하면 바로 새 파일을 받는다.
        SEND_FILE_MAX_AGE_DEFAULT=timedelta(days=365),
    )

    @app.url_defaults
    def static_version(endpoint, values):
        if endpoint == "static" and "filename" in values:
            path = os.path.join(app.static_folder, values["filename"])
            values["v"] = int(os.stat(path).st_mtime)

    conn = db.connect(app.config["DATABASE_PATH"])
    db.init_db(conn)
    conn.close()

    app.register_blueprint(pages_bp)
    app.register_blueprint(posts_bp)
    app.register_blueprint(rag_bp)
    app.register_blueprint(agent_bp)

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return _error(error.code, error.message, error.status)

    @app.errorhandler(LLMError)
    def handle_llm_error(error):
        return _error("LLM_ERROR", str(error), 502)

    @app.errorhandler(IndexNotReady)
    def handle_index_not_ready(error):
        return _error("INDEX_NOT_READY", str(error), 503)

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        code, message = HTTP_ERRORS.get(error.code, ("INTERNAL", error.name))
        if request.path.startswith("/api/"):
            return _error(code, message, error.code)
        return render_template("error.html", status=error.code, message=message), error.code

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        if not request.path.startswith("/api/"):
            raise error
        app.logger.exception("API 처리 중 오류")
        return _error("INTERNAL", "서버 내부 오류가 발생했습니다.", 500)

    return app
