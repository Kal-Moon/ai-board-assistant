from app.extensions import db
from app.models import Post, Tag, post_tags
from app.utils.errors import bad_request

MAX_TAG_LEN = 50
MAX_TAGS_PER_POST = 10


def get_or_create_tags(names: list[str]) -> list[Tag]:
    """태그 이름 목록 → Tag 객체 목록 (없으면 생성)

    1. 공백 제거(strip), 빈 문자열 제거, 소문자 통일, 중복 제거
    2. 이미 있는 태그 조회: Tag.query.filter(Tag.name.in_(names)).all()
    3. 없는 이름만 Tag(name=...) 생성 후 db.session.add
    4. commit 은 하지 않는다 (호출한 post_service 가 글 저장과 함께 commit)
    """
    if not isinstance(names, list):
        raise bad_request("tags 는 문자열 목록이어야 합니다.")

    # 1. 정리: "Flask", " flask " → "flask". dict.fromkeys 로 입력 순서 유지하며 중복 제거
    cleaned = [n.strip().lower() for n in names if isinstance(n, str) and n.strip()]
    cleaned = list(dict.fromkeys(cleaned))
    if len(cleaned) > MAX_TAGS_PER_POST:
        raise bad_request(f"태그는 최대 {MAX_TAGS_PER_POST}개까지 달 수 있습니다.")
    for name in cleaned:
        if len(name) > MAX_TAG_LEN:
            raise bad_request(f"태그는 {MAX_TAG_LEN}자 이하로 입력해 주세요.")
    if not cleaned:
        return []

    # 2. 이미 있는 태그: SELECT * FROM tags WHERE name IN (...)
    existing = {t.name: t for t in Tag.query.filter(Tag.name.in_(cleaned)).all()}

    # 3. 없는 것만 새로 만들기 (commit 은 호출한 쪽에서)
    result = []
    for name in cleaned:
        tag = existing.get(name)
        if tag is None:
            tag = Tag(name=name)
            db.session.add(tag)
        result.append(tag)
    return result


def list_popular_tags(limit: int = 20) -> list[dict]:
    """많이 쓰인 태그 순으로 [{name, count}] 반환 (삭제된 글은 세지 않음)

    SELECT tags.name, COUNT(posts.post_id) AS cnt
    FROM tags
    JOIN post_tags ON post_tags.tag_id = tags.tag_id
    JOIN posts     ON posts.post_id = post_tags.post_id AND posts.deleted_at IS NULL
    GROUP BY tags.tag_id, tags.name
    ORDER BY cnt DESC, tags.name
    LIMIT :limit
    """
    count = db.func.count(Post.post_id).label("count")
    rows = (
        db.session.query(Tag.name, count)
        .join(post_tags, post_tags.c.tag_id == Tag.tag_id)
        .join(Post, db.and_(Post.post_id == post_tags.c.post_id, Post.deleted_at.is_(None)))
        .group_by(Tag.tag_id, Tag.name)
        .order_by(count.desc(), Tag.name)
        .limit(limit)
        .all()
    )
    return [{"name": name, "count": cnt} for name, cnt in rows]
