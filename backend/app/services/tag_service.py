from app.extensions import db
from app.models import Tag


def get_or_create_tags(names: list[str]) -> list[Tag]:
    """태그 이름 목록 → Tag 객체 목록 (없으면 생성)

    TODO(D1):
    1. 공백 제거(strip), 빈 문자열 제거, 소문자 통일(선택), 중복 제거
    2. 이미 있는 태그 조회: Tag.query.filter(Tag.name.in_(names)).all()
    3. 없는 이름만 Tag(name=...) 생성 후 db.session.add
    4. commit 은 하지 않는다 (호출한 post_service 가 글 저장과 함께 commit)
    """
    raise NotImplementedError


def list_popular_tags(limit: int = 20) -> list[dict]:
    """많이 쓰인 태그 순으로 [{name, count}] 반환

    TODO(D1, 선택): post_tags 조인 + group_by + count
    """
    raise NotImplementedError
