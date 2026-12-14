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
  title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL, created_at TEXT NOT NULL);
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
CREATE INDEX IF NOT EXISTS posts_newest ON posts (created_at DESC, id DESC);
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
    with conn() as c:
        tags = _all_tags(c)
        counts = dict(c.execute("SELECT post_id, COUNT(*) FROM comments GROUP BY post_id").fetchall())
        return [{**dict(r), "tags": tags.get(r["id"], []), "comment_count": counts.get(r["id"], 0)}
                for r in c.execute("SELECT * FROM posts ORDER BY created_at DESC, id DESC")]


def page_posts(tag, limit, offset):
    """최신순 글 중 한 쪽만 DB에서 읽는다. (조건에 맞는 전체 글 수, 글 목록). tag가 ""이면 모든 글"""
    where, args = "", ()
    if tag:
        where = """WHERE id IN (SELECT pt.post_id FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
                                WHERE t.name = ? COLLATE NOCASE)"""
        args = (tag,)
    with conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM posts {where}", args).fetchone()[0]
        rows = c.execute(f"""SELECT *, (SELECT COUNT(*) FROM comments WHERE post_id = posts.id) AS comment_count
                             FROM posts {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""", (*args, limit, offset))
        return total, [{**dict(r), "tags": _tags_of(c, r["id"])} for r in rows]


def all_posts_full():
    with conn() as c:
        tags, comments = _all_tags(c), defaultdict(list)
        for r in c.execute("SELECT post_id, id, author, body, created_at FROM comments ORDER BY created_at, id"):
            comment = dict(r)
            comments[comment.pop("post_id")].append(comment)
        return [{**dict(r), "tags": tags.get(r["id"], []), "comments": comments.get(r["id"], [])}
                for r in c.execute("SELECT * FROM posts ORDER BY id")]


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
        pid = cur.lastrowid
        for name in dict.fromkeys(t.strip() for t in tags if t.strip()):
            c.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
            tid = c.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
            c.execute("INSERT OR IGNORE INTO post_tags VALUES (?, ?)", (pid, tid))
        return pid


def add_comment(post_id, author, body, created_at=None):
    with conn() as c:
        cur = c.execute("INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                        (post_id, author, body, created_at or now()))
        return cur.lastrowid


def content_version():
    """글이나 댓글이 늘거나 줄면 달라지는 값. 다른 프로세스가 바꾼 것도 검색 인덱스가 알아채게 한다."""
    with conn() as c:
        return tuple(c.execute("""SELECT (SELECT COUNT(*) FROM posts), (SELECT MAX(id) FROM posts),
                                         (SELECT COUNT(*) FROM comments), (SELECT MAX(id) FROM comments)""").fetchone())


# ---------- 임베딩 캐시 ----------
# shortcut: 글이 바뀌어 안 쓰게 된 벡터를 지우지 않음, 글 수정 기능이 생기면 정리 필요
def get_embeddings():
    with conn() as c:
        return {r["key"]: r["vector"] for r in c.execute("SELECT key, vector FROM embeddings")}


def embedding_keys():
    with conn() as c:
        return {r["key"] for r in c.execute("SELECT key FROM embeddings")}


def embedding_count():
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0]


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
