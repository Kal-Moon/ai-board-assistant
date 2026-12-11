"""공통 에러. (완성)

service 에서 `raise ApiError(404, "POST_NOT_FOUND", "게시글을 찾을 수 없습니다.")` 처럼 던지면
여기 핸들러가 {"error": ..., "message": ...} JSON 으로 바꿔서 응답한다.
→ api 라우트에서 try/except 를 쓸 필요가 없다.
"""
from flask import jsonify


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str = "리소스") -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what}를 찾을 수 없습니다.")


def bad_request(message: str) -> ApiError:
    return ApiError(400, "BAD_REQUEST", message)


def wrong_password() -> ApiError:
    return ApiError(403, "WRONG_PASSWORD", "비밀번호가 일치하지 않습니다.")


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(e: ApiError):
        return jsonify(error=e.code, message=e.message), e.status

    @app.errorhandler(404)
    def handle_404(e):
        return jsonify(error="NOT_FOUND", message="요청한 주소가 없습니다."), 404

    @app.errorhandler(405)
    def handle_405(e):
        return jsonify(error="METHOD_NOT_ALLOWED", message="허용되지 않은 메서드입니다."), 405

    @app.errorhandler(NotImplementedError)
    def handle_not_implemented(e):
        return jsonify(error="NOT_IMPLEMENTED", message="아직 구현되지 않았습니다 (TODO)."), 501

    @app.errorhandler(500)
    def handle_500(e):
        return jsonify(error="INTERNAL_ERROR", message="서버 오류가 발생했습니다."), 500
