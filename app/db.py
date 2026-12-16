"""[Day 1] SQLite 저장소: 게시글/댓글/태그 + tool·agent 로그."""
import json
import os
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime

DB_PATH = os.environ.get("BOARD_DB", os.path.join(os.path.dirname(__file__), "board.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL, created_at TEXT NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id INTEGER NOT NULL REFERENCES posts(id),
  author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tags (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS post_tags (
  post_id INTEGER NOT NULL REFERENCES posts(id), tag_id INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id));
CREATE TABLE IF NOT EXISTS tool_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, input TEXT, ok INTEGER, output TEXT,
  ms INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS agent_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, request TEXT, intent TEXT, steps TEXT, answer TEXT,
  tools_used TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS comments_by_post ON comments (post_id);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def conn():
    """with conn() as c: — 성공하면 commit, 예외면 rollback, 끝나면 항상 close.
    (sqlite3 연결의 기본 with는 close하지 않아서 Windows에서 board.db가 잠긴다)"""
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row  # row["title"]처럼 이름으로 접근
    c.execute("PRAGMA foreign_keys = ON")
    try:
        with c:
            yield c
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        have = {r["name"] for r in c.execute("PRAGMA table_info(posts)")}
        for name, kind in (("hidden", "INTEGER NOT NULL DEFAULT 0"), ("updated_at", "TEXT")):  # 전에 만든 DB에는 없는 열
            if name not in have:
                c.execute(f"ALTER TABLE posts ADD COLUMN {name} {kind}")
        c.execute("DROP INDEX IF EXISTS posts_newest")
        c.execute("CREATE INDEX IF NOT EXISTS posts_by_hidden ON posts (hidden, created_at DESC, id DESC)")


# ---------- 게시글 ----------
def _tags_of(c, post_id):
    rows = c.execute(
        "SELECT t.name FROM tags t JOIN post_tags pt ON pt.tag_id = t.id WHERE pt.post_id = ? ORDER BY t.name",
        (post_id,))
    return [r["name"] for r in rows]


def _all_tags(c):
    """{글 번호: [태그]}. 글마다 따로 조회하면 글이 만 개일 때 느려서 한 번에 읽는다."""
    tags = defaultdict(list)
    for r in c.execute("SELECT pt.post_id, t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id ORDER BY t.name"):
        tags[r["post_id"]].append(r["name"])
    return tags


def list_posts():
    """숨기지 않은 모든 글 (최신순)."""
    with conn() as c:
        tags = _all_tags(c)
        counts = dict(c.execute("SELECT post_id, COUNT(*) FROM comments GROUP BY post_id").fetchall())
        return [{**dict(r), "tags": tags.get(r["id"], []), "comment_count": counts.get(r["id"], 0)}
                for r in c.execute("SELECT * FROM posts WHERE hidden = 0 ORDER BY created_at DESC, id DESC")]


def _tags_in(c, ids):
    """{글 번호: [태그]} — ids에 있는 글만. ids는 json_each로 넘겨서 글 번호가 많아도 SQL 변수 개수 한도에 걸리지 않게."""
    tags = defaultdict(list)
    for r in c.execute("""SELECT pt.post_id, t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
                          WHERE pt.post_id IN (SELECT value FROM json_each(?)) ORDER BY t.name""", (json.dumps(ids),)):
        tags[r["post_id"]].append(r["name"])
    return tags


def find_posts(tag=None, date_from=None, date_to=None, ids=None):
    """숨기지 않은 글 중 태그와 기간(YYYY-MM-DD, 양 끝 포함)이 맞는 글을 최신순으로. ids를 주면 그 글들 중에서만.
    거르기는 SQL이 하고, 본문은 읽지 않는다."""
    where, args = "WHERE hidden = 0", []
    if ids is not None:  # 검색에 걸린 글만 읽는다. json_each라 글 번호가 많아도 SQL 변수 개수 한도에 걸리지 않는다
        where += " AND id IN (SELECT value FROM json_each(?))"
        args.append(json.dumps(list(ids)))
    if tag:  # 태그 대소문자 무시는 page_posts와 같은 방식 (영문만)
        where += """ AND id IN (SELECT pt.post_id FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
                                WHERE t.name = ? COLLATE NOCASE)"""
        args.append(tag)
    if date_from:
        where += " AND substr(created_at, 1, 10) >= ?"
        args.append(date_from)
    if date_to:
        where += " AND substr(created_at, 1, 10) <= ?"
        args.append(date_to)
    with conn() as c:
        rows = [dict(r) for r in c.execute(f"""SELECT id, title, author, created_at,
                    (SELECT COUNT(*) FROM comments WHERE post_id = posts.id) AS comment_count
                    FROM posts {where} ORDER BY created_at DESC, id DESC""", args)]
        tags = _tags_in(c, [r["id"] for r in rows])
    return [{**r, "tags": tags.get(r["id"], [])} for r in rows]


def visible_tags():
    """숨기지 않은 글에 붙은 태그 이름들."""
    with conn() as c:
        return {r[0] for r in c.execute("""SELECT DISTINCT t.name FROM tags t JOIN post_tags pt ON pt.tag_id = t.id
                                           JOIN posts p ON p.id = pt.post_id WHERE p.hidden = 0""")}


def page_posts(tag, limit, offset, hidden=False):
    """최신순 글 중 한 쪽만 DB에서 읽는다. (조건에 맞는 전체 글 수, 글 목록). tag가 ""이면 모든 글, hidden이면 숨긴 글만"""
    where, args = "WHERE hidden = ?", (int(hidden),)
    if tag:
        where += """ AND id IN (SELECT pt.post_id FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
                                WHERE t.name = ? COLLATE NOCASE)"""
        args += (tag,)
    with conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM posts {where}", args).fetchone()[0]
        rows = c.execute(f"""SELECT *, (SELECT COUNT(*) FROM comments WHERE post_id = posts.id) AS comment_count
                             FROM posts {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""", (*args, limit, offset))
        return total, [{**dict(r), "tags": _tags_of(c, r["id"])} for r in rows]


def posts_before(created_at, post_id, limit):
    """숨기지 않은 글 중 (created_at, id) 글보다 오래된 글을 최신순으로 limit개. created_at이 None이면 가장 최신부터.
    키셋 페이지네이션: "몇 번째부터"가 아니라 "이 글 다음부터"라서 쪽을 넘기는 사이 새 글이 올라와도 밀리지 않는다."""
    where, args = ("AND (created_at, id) < (?, ?)", (created_at, post_id)) if created_at is not None else ("", ())
    with conn() as c:
        return [dict(r) for r in c.execute(f"""SELECT id, title, created_at FROM posts WHERE hidden = 0 {where}
                                               ORDER BY created_at DESC, id DESC LIMIT ?""", (*args, limit))]


def all_posts_full():
    """검색 인덱스에 넣을 글. 숨긴 글은 빠진다."""
    with conn() as c:
        tags, comments = _all_tags(c), defaultdict(list)
        for r in c.execute("SELECT post_id, id, author, body, created_at FROM comments ORDER BY created_at, id"):
            comment = dict(r)
            comments[comment.pop("post_id")].append(comment)
        return [{**dict(r), "tags": tags.get(r["id"], []), "comments": comments.get(r["id"], [])}
                for r in c.execute("SELECT * FROM posts WHERE hidden = 0 ORDER BY id")]


def get_post(post_id):
    with conn() as c:
        row = c.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if not row:
            return None
        comments = c.execute("SELECT id, author, body, created_at FROM comments WHERE post_id = ? ORDER BY created_at, id",
                             (post_id,))
        return {**dict(row), "tags": _tags_of(c, post_id), "comments": [dict(r) for r in comments]}


def create_post(title, body, author, tags, created_at=None):
    with conn() as c:
        cur = c.execute("INSERT INTO posts (title, body, author, created_at) VALUES (?, ?, ?, ?)",
                        (title, body, author, created_at or now()))
        _set_tags(c, cur.lastrowid, tags)
        return cur.lastrowid


def _set_tags(c, post_id, tags):
    c.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
    for name in dict.fromkeys(t.strip() for t in tags if t.strip()):
        c.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
        c.execute("INSERT OR IGNORE INTO post_tags SELECT ?, id FROM tags WHERE name = ?", (post_id, name))


def _changed(c):
    """글 수가 그대로인 변경(수정, 숨기기)도 content_version()이 달라지게 DB에 있는 숫자를 하나 올린다."""
    c.execute(f"PRAGMA user_version = {c.execute('PRAGMA user_version').fetchone()[0] + 1}")


def update_post(post_id, title, body, author, tags):
    with conn() as c:
        c.execute("UPDATE posts SET title = ?, body = ?, author = ?, updated_at = ? WHERE id = ?",
                  (title, body, author, now(), post_id))
        _set_tags(c, post_id, tags)
        _changed(c)


def set_hidden(post_id, hidden):
    with conn() as c:
        c.execute("UPDATE posts SET hidden = ? WHERE id = ?", (int(hidden), post_id))
        _changed(c)


def delete_post(post_id):
    """글과 그 댓글, 태그 연결을 함께 지운다. 되돌릴 수 없다."""
    with conn() as c:
        c.execute("DELETE FROM comments WHERE post_id = ?", (post_id,))
        c.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
        c.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        _changed(c)


def add_comment(post_id, author, body, created_at=None):
    with conn() as c:
        cur = c.execute("INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                        (post_id, author, body, created_at or now()))
        return cur.lastrowid


def content_version():
    """글이나 댓글이 늘거나 바뀌면 달라지는 값. 다른 프로세스가 바꾼 것도 검색 인덱스가 알아채게 한다."""
    with conn() as c:
        return tuple(c.execute("""SELECT (SELECT COUNT(*) FROM posts), (SELECT MAX(id) FROM posts),
                                         (SELECT COUNT(*) FROM comments), (SELECT MAX(id) FROM comments)""").fetchone()
                     ) + (c.execute("PRAGMA user_version").fetchone()[0],)


# ---------- 임베딩 캐시 ----------
def get_embeddings():
    with conn() as c:
        return {r["key"]: r["vector"] for r in c.execute("SELECT key, vector FROM embeddings")}


def embedding_keys():
    with conn() as c:
        return {r["key"] for r in c.execute("SELECT key FROM embeddings")}


def embedding_count():
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0]


def delete_embeddings(keys):
    with conn() as c:
        c.executemany("DELETE FROM embeddings WHERE key = ?", [(k,) for k in keys])


def save_embeddings(items):
    with conn() as c:
        c.executemany("INSERT OR REPLACE INTO embeddings VALUES (?, ?)", items)


def log_tool(tool, inp, ok, output, ms):
    with conn() as c:
        c.execute("INSERT INTO tool_logs (tool, input, ok, output, ms, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                  (tool, json.dumps(inp, ensure_ascii=False), int(ok),
                   json.dumps(output, ensure_ascii=False)[:2000], ms, now()))


def log_agent(request, intent, steps, answer, tools_used):
    with conn() as c:
        cur = c.execute(
            "INSERT INTO agent_logs (request, intent, steps, answer, tools_used, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (request, intent, json.dumps(steps, ensure_ascii=False), answer,
             json.dumps(tools_used, ensure_ascii=False), now()))
        return cur.lastrowid


def recent_logs(table, limit=20):
    assert table in ("tool_logs", "agent_logs")  # 테이블 이름은 SQL 파라미터로 못 넣으므로 화이트리스트
    with conn() as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (limit,))]
