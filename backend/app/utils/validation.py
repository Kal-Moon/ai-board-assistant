"""service 공통 입력 검증. 실패하면 bad_request(400) 를 던진다."""
from app.utils.errors import bad_request

MIN_PASSWORD_LEN = 4


def require_text(value, field: str, max_len: int | None = None) -> str:
    """앞뒤 공백 제거 후 빈 값/길이 초과 검사 → 정리된 문자열 반환"""
    if not isinstance(value, str) or not value.strip():
        raise bad_request(f"{field}을(를) 입력해 주세요.")
    value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise bad_request(f"{field}은(는) {max_len}자 이하로 입력해 주세요.")
    return value


def require_password(value) -> str:
    """비밀번호는 공백도 그대로 의미가 있으므로 strip 하지 않는다"""
    if not isinstance(value, str) or len(value) < MIN_PASSWORD_LEN:
        raise bad_request(f"비밀번호는 {MIN_PASSWORD_LEN}자 이상이어야 합니다.")
    return value
