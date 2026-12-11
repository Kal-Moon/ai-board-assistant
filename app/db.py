"""게시판 SQLite 접근 함수 모음. 라우트와 tool은 SQL을 직접 쓰지 않고 여기를 거친다."""

import sqlite3
from datetime import datetime

import config


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def connect(path=None):
    conn = sqlite3.connect(path or config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
    # 조회수 열이 없던 예전 DB에도 붙인다.
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(posts)")}
    if "view_count" not in columns:
        conn.execute("ALTER TABLE posts ADD COLUMN view_count INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_posts_views ON posts(view_count DESC, created_at DESC)")
    conn.commit()


def _keyword(where, params, term):
    """제목이나 본문에 term이 들어간 글. LIKE 특수문자는 글자 그대로 찾도록 이스케이프한다."""
    pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    where.append("(p.title LIKE ? ESCAPE '\\' OR p.body LIKE ? ESCAPE '\\')")
    params += [pattern, pattern]


def _tags_by_post(conn, post_ids):
    tags = {post_id: [] for post_id in post_ids}
    if not post_ids:
        return tags
    marks = ",".join("?" * len(post_ids))
    rows = conn.execute(
        f"""
        SELECT pt.post_id, t.name
        FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
        WHERE pt.post_id IN ({marks})
        ORDER BY pt.rowid
        """,
        post_ids,
    )
    for row in rows:
        tags[row["post_id"]].append(row["name"])
    return tags


LIST_SORTS = {
    "latest": "p.created_at DESC, p.id DESC",
    "comments": "comment_count DESC, p.created_at DESC, p.id DESC",
    "views": "p.view_count DESC, p.created_at DESC, p.id DESC",
}


def list_posts(conn, q=None, tag=None, page=1, size=20, sort="latest"):
    where, params = [], []
    if q:
        _keyword(where, params, q)
    if tag:
        where.append(
            """p.id IN (
                 SELECT pt.post_id FROM post_tags pt
                 JOIN tags t ON t.id = pt.tag_id WHERE t.name = ?
               )"""
        )
        params.append(tag)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    total = conn.execute(f"SELECT COUNT(*) FROM posts p {where_sql}", params).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT p.id, p.title, p.author, p.created_at, p.view_count,
               substr(p.body, 1, 140) AS snippet,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p {where_sql}
        ORDER BY {LIST_SORTS[sort]}
        LIMIT ? OFFSET ?
        """,
        params + [size, (page - 1) * size],
    ).fetchall()

    tags = _tags_by_post(conn, [row["id"] for row in rows])
    items = [{**dict(row), "tags": tags[row["id"]]} for row in rows]
    return {"items": items, "total": total, "page": page, "size": size}


def search_posts(conn, terms=(), tags=(), date_from=None, date_to=None, limit=10):
    """키워드(모두 포함), 태그(하나 이상 포함), 작성일 범위로 게시글을 찾는다. 최신순."""
    where, params = [], []
    for term in terms:
        _keyword(where, params, term)
    if tags:
        marks = ",".join("?" * len(tags))
        where.append(
            f"""p.id IN (
                  SELECT pt.post_id FROM post_tags pt
                  JOIN tags t ON t.id = pt.tag_id WHERE t.name IN ({marks})
                )"""
        )
        params += list(tags)
    if date_from:
        where.append("substr(p.created_at, 1, 10) >= ?")
        params.append(date_from)
    if date_to:
        where.append("substr(p.created_at, 1, 10) <= ?")
        params.append(date_to)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    rows = conn.execute(
        f"""
        SELECT p.id AS post_id, p.title, p.author, p.created_at, substr(p.body, 1, 120) AS snippet,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p {where_sql}
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT ?
        """,
        params + [limit],
    ).fetchall()
    tags = _tags_by_post(conn, [row["post_id"] for row in rows])
    return [{**dict(row), "tags": tags[row["post_id"]]} for row in rows]


def list_post_ids(conn):
    return [row["id"] for row in conn.execute("SELECT id FROM posts ORDER BY id")]


def list_tag_names(conn):
    """많이 쓰인 순서로 태그 이름을 돌려준다."""
    rows = conn.execute(
        """
        SELECT t.name FROM tags t
        LEFT JOIN post_tags pt ON pt.tag_id = t.id
        GROUP BY t.id ORDER BY COUNT(pt.post_id) DESC, t.name
        """
    )
    return [row["name"] for row in rows]


def post_exists(conn, post_id):
    return conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone() is not None


def get_post(conn, post_id):
    row = conn.execute(
        "SELECT id, title, body, author, view_count, created_at FROM posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    if row is None:
        return None
    comments = conn.execute(
        """
        SELECT id, author, body, created_at FROM comments
        WHERE post_id = ? ORDER BY created_at, id
        """,
        (post_id,),
    ).fetchall()
    return {
        **dict(row),
        "tags": _tags_by_post(conn, [post_id])[post_id],
        "comments": [dict(comment) for comment in comments],
    }


def _set_tags(conn, post_id, tags):
    conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
    for name in tags:
        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        conn.execute(
            "INSERT OR IGNORE INTO post_tags (post_id, tag_id) SELECT ?, id FROM tags WHERE name = ?", (post_id, name)
        )


def create_post(conn, title, body, author, tags, created_at=None):
    with conn:
        cursor = conn.execute(
            "INSERT INTO posts (title, body, author, created_at) VALUES (?, ?, ?, ?)",
            (title, body, author, created_at or now_iso()),
        )
        post_id = cursor.lastrowid
        _set_tags(conn, post_id, tags)
    return post_id


def add_view(conn, post_id):
    with conn:
        conn.execute("UPDATE posts SET view_count = view_count + 1 WHERE id = ?", (post_id,))


def add_comment(conn, post_id, author, body, created_at=None):
    created_at = created_at or now_iso()
    with conn:
        cursor = conn.execute(
            "INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
            (post_id, author, body, created_at),
        )
    return {
        "id": cursor.lastrowid,
        "author": author,
        "body": body,
        "created_at": created_at,
    }
