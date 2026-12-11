"""create_app(): 조립만 한다. 로직은 넣지 않는다. (완성)"""
from flask import Flask
from .config import Config
from .extensions import db, cors
from .utils.errors import register_error_handlers


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.json.ensure_ascii = False  # 응답 JSON에서 한글이 \uXXXX 로 깨지지 않게

    db.init_app(app)
    cors.init_app(app, origins=app.config["CORS_ORIGINS"])

    from . import models  # noqa: F401  모든 모델 로드

    from .api.categories import bp as categories_bp
    from .api.posts import bp as posts_bp
    from .api.comments import bp as comments_bp
    from .api.tags import bp as tags_bp

    app.register_blueprint(categories_bp, url_prefix="/api/categories")
    app.register_blueprint(posts_bp, url_prefix="/api/posts")
    app.register_blueprint(comments_bp, url_prefix="/api")
    app.register_blueprint(tags_bp, url_prefix="/api/tags")

    # TODO(D3): AI 에이전트 API 등록
    # from .api.agent import bp as agent_bp
    # app.register_blueprint(agent_bp, url_prefix="/api/agent")

    register_error_handlers(app)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app
