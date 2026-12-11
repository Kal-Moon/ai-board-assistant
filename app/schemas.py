"""요청 입력 검증. 오류 응답 모양: {ok: false, error_code, message, field?}"""


class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status, self.code, self.field = status, code, field

    def body(self):
        out = {"ok": False, "error_code": self.code, "message": str(self)}
        if self.field:
            out["field"] = self.field
        return out


def bad(field, message):
    return ApiError(400, "VALIDATION_ERROR", message, field)


def json_object(data):
    if not isinstance(data, dict):
        raise bad(None, "JSON 객체 본문이 필요합니다")
    return data


def req_str(data, name, lo, hi):
    value = data.get(name)
    if not isinstance(value, str) or not lo <= len(value.strip()) <= hi:
        raise bad(name, f"{name}는 {lo}~{hi}자 문자열이어야 합니다")
    return value.strip()


def new_post(data):
    """(title, body, author, tags). 작성자는 로그인 없이 임의 문자열을 받는다."""
    data = json_object(data)
    title = req_str(data, "title", 2, 100)
    body = req_str(data, "body", 5, 5000)
    author = req_str(data, "author", 1, 30)
    tags = data.get("tags") or []
    if (not isinstance(tags, list) or len(tags) > 5
            or not all(isinstance(t, str) and 1 <= len(t.strip().lstrip("#").strip()) <= 20 for t in tags)):
        raise bad("tags", "tags는 1~20자 문자열 0~5개의 목록이어야 합니다")
    return title, body, author, tags


def new_comment(data):
    """(author, body)"""
    data = json_object(data)
    return req_str(data, "author", 1, 30), req_str(data, "body", 1, 2000)
