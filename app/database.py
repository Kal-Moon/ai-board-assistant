"""SQLite 저장소. SQL 값은 모두 ? 자리표시자로 넘긴다."""
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone

import app

SEOUL = timezone(timedelta(hours=9))
TABLES = ["post_tags", "comments", "tags", "posts"]  # 지우는 순서: 자식 먼저
SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  title       TEXT NOT NULL,
  body        TEXT NOT NULL,
  author      TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id     INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  author      TEXT NOT NULL,
  body        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
  id    INTEGER PRIMARY KEY AUTOINCREMENT,
  name  TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS post_tags (
  post_id  INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id   INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id);
"""


def now_iso(dt=None):
    """시각 문자열 형식(+09:00, 초 단위)을 하나로 맞춰 문자열 정렬이 시간순이 되게 한다."""
    return (dt or datetime.now(SEOUL)).astimezone(SEOUL).replace(microsecond=0).isoformat()


@contextmanager
def _tx():
    """연결을 열고, 블록이 끝나면 커밋(예외면 롤백)한 뒤 닫는다."""
    with closing(sqlite3.connect(app.DB_PATH, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def init_schema():
    with _tx() as conn:
        conn.executescript(SCHEMA)


def drop_all():
    with _tx() as conn:
        for table in TABLES:  # 이름은 위 고정 목록에서만 온다
            conn.execute(f"DROP TABLE IF EXISTS {table}")


def clean_tags(tags):
    """공백과 앞의 #을 없애고, 대소문자만 다른 중복을 제거한다 (최대 5개)."""
    out, seen = [], set()
    for tag in tags:
        tag = tag.strip().lstrip("#").strip()
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out[:5]


def _tags_of(conn, post_id):
    rows = conn.execute("SELECT t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
                        "WHERE pt.post_id = ? ORDER BY pt.rowid", (post_id,))
    return [r["name"] for r in rows]


def list_posts():
    with _tx() as conn:
        rows = conn.execute("SELECT id, title, author, created_at FROM posts "
                            "ORDER BY created_at DESC, id DESC").fetchall()
        return [{**dict(r), "tags": _tags_of(conn, r["id"])} for r in rows]


def get_post(post_id):
    """글이 없으면 None."""
    with _tx() as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        comments = conn.execute("SELECT author, body, created_at FROM comments "
                                "WHERE post_id = ? ORDER BY created_at, id", (post_id,))
        return {**dict(row), "tags": _tags_of(conn, post_id), "comments": [dict(c) for c in comments]}


def create_post(title, body, author, tags, created_at=None):
    """글과 태그를 한 트랜잭션으로 저장하고 새 id를 돌려준다."""
    with _tx() as conn:
        post_id = conn.execute("INSERT INTO posts(title, body, author, created_at) VALUES (?, ?, ?, ?)",
                               (title, body, author, created_at or now_iso())).lastrowid
        for name in clean_tags(tags):
            conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
            tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
            conn.execute("INSERT OR IGNORE INTO post_tags(post_id, tag_id) VALUES (?, ?)", (post_id, tag_id))
        return post_id


def add_comment(post_id, author, body, created_at=None):
    """글이 없으면 None."""
    with _tx() as conn:
        if conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone() is None:
            return None
        comment = {"author": author, "body": body, "created_at": created_at or now_iso()}
        conn.execute("INSERT INTO comments(post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                     (post_id, *comment.values()))
        return comment
