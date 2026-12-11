"""비로그인 게시판: 글/댓글마다 비밀번호를 받아 해시로 저장하고, 수정/삭제 시 비교한다. (완성)"""
from werkzeug.security import generate_password_hash, check_password_hash


def hash_password(raw: str) -> str:
    return generate_password_hash(raw)


def verify_password(password_hash: str, raw: str) -> bool:
    return check_password_hash(password_hash, raw or "")
