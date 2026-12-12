import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "board.db"


def get_db_path() -> Path:
    raw = os.getenv("DATABASE_PATH", "").strip()
    if not raw:
        return DEFAULT_DB_PATH
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Create normalized board tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                author TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                author TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS post_tags (
                post_id INTEGER NOT NULL,
                tag_id INTEGER NOT NULL,
                PRIMARY KEY (post_id, tag_id),
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS post_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                post_title TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                embedding TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS post_chunks_fts USING fts5(
                chunk_id UNINDEXED,
                post_id UNINDEXED,
                post_title,
                content,
                tokenize = 'trigram'
            );

            CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments(post_id);
            CREATE INDEX IF NOT EXISTS idx_post_tags_tag_id ON post_tags(tag_id);
            CREATE INDEX IF NOT EXISTS idx_post_chunks_post_id ON post_chunks(post_id);
            """
        )


def _normalize_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        item = tag.strip().lstrip("#")
        if item and item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


def _fetch_tags_map(conn: sqlite3.Connection, post_ids: list[int]) -> dict[int, list[str]]:
    if not post_ids:
        return {}
    placeholders = ",".join("?" for _ in post_ids)
    rows = conn.execute(
        f"""
        SELECT pt.post_id, t.name
        FROM post_tags pt
        JOIN tags t ON t.id = pt.tag_id
        WHERE pt.post_id IN ({placeholders})
        ORDER BY t.id ASC
        """,
        post_ids,
    ).fetchall()
    result: dict[int, list[str]] = {pid: [] for pid in post_ids}
    for row in rows:
        result[row["post_id"]].append(row["name"])
    return result


def list_posts(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT p.id, p.title, p.body, p.author, p.created_at,
                   COUNT(c.id) AS comment_count
            FROM posts p
            LEFT JOIN comments c ON c.post_id = p.id
            GROUP BY p.id
            ORDER BY p.created_at DESC, p.id DESC
            """
        ).fetchall()
        post_ids = [row["id"] for row in rows]
        tags_map = _fetch_tags_map(conn, post_ids)
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "body": row["body"],
                "author": row["author"],
                "tags": tags_map.get(row["id"], []),
                "comment_count": row["comment_count"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]


def get_post(post_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, title, body, author, created_at FROM posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        if row is None:
            return None

        tags_map = _fetch_tags_map(conn, [post_id])
        comment_rows = conn.execute(
            """
            SELECT id, author, body, created_at
            FROM comments
            WHERE post_id = ?
            ORDER BY created_at ASC, id ASC
            """,
            (post_id,),
        ).fetchall()

        return {
            "id": row["id"],
            "title": row["title"],
            "body": row["body"],
            "author": row["author"],
            "tags": tags_map.get(post_id, []),
            "comments": [
                {
                    "id": c["id"],
                    "author": c["author"],
                    "body": c["body"],
                    "created_at": c["created_at"],
                }
                for c in comment_rows
            ],
            "created_at": row["created_at"],
        }


def create_post(
    title: str,
    body: str,
    author: str,
    tags: list[str] | None = None,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    timestamp = created_at or datetime.now().isoformat(timespec="seconds")
    clean_tags = _normalize_tags(tags or [])

    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO posts (title, body, author, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (title.strip(), body.strip(), author.strip(), timestamp),
        )
        post_id = int(cursor.lastrowid)

        for tag_name in clean_tags:
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
            tag_row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (tag_name,)
            ).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO post_tags (post_id, tag_id) VALUES (?, ?)",
                (post_id, tag_row["id"]),
            )

    post = get_post(post_id, db_path=db_path)
    assert post is not None
    return post


def create_comment(
    post_id: int,
    author: str,
    body: str,
    created_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    timestamp = created_at or datetime.now().isoformat(timespec="seconds")

    with get_connection(db_path) as conn:
        exists = conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone()
        if exists is None:
            return None

        cursor = conn.execute(
            """
            INSERT INTO comments (post_id, author, body, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (post_id, author.strip(), body.strip(), timestamp),
        )
        comment_id = int(cursor.lastrowid)

    return {
        "id": comment_id,
        "post_id": post_id,
        "author": author.strip(),
        "body": body.strip(),
        "created_at": timestamp,
    }


def update_post(
    post_id: int,
    title: str,
    body: str = "",
    tags: list[str] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    clean_tags = _normalize_tags(tags or [])

    with get_connection(db_path) as conn:
        exists = conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone()
        if exists is None:
            return None

        conn.execute(
            "UPDATE posts SET title = ?, body = ? WHERE id = ?",
            (title.strip(), body.strip(), post_id),
        )
        conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))

        for tag_name in clean_tags:
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
            tag_row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (tag_name,)
            ).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO post_tags (post_id, tag_id) VALUES (?, ?)",
                (post_id, tag_row["id"]),
            )

    return get_post(post_id, db_path=db_path)


def delete_post(post_id: int, db_path: Path | None = None) -> bool:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM post_chunks_fts WHERE post_id = ?", (post_id,))
        cursor = conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        return cursor.rowcount > 0


def delete_post_chunks(post_id: int, db_path: Path | None = None) -> None:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM post_chunks_fts WHERE post_id = ?", (post_id,))
        conn.execute("DELETE FROM post_chunks WHERE post_id = ?", (post_id,))


def replace_post_chunks(
    post_id: int,
    post_title: str,
    chunks: list[str],
    embeddings: list[list[float]],
    db_path: Path | None = None,
) -> int:
    timestamp = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM post_chunks_fts WHERE post_id = ?", (post_id,))
        conn.execute("DELETE FROM post_chunks WHERE post_id = ?", (post_id,))
        for idx, (content, vector) in enumerate(zip(chunks, embeddings)):
            cursor = conn.execute(
                """
                INSERT INTO post_chunks (post_id, post_title, chunk_index, content, embedding, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (post_id, post_title, idx, content, json.dumps(vector), timestamp),
            )
            chunk_id = int(cursor.lastrowid)
            conn.execute(
                """
                INSERT INTO post_chunks_fts (chunk_id, post_id, post_title, content)
                VALUES (?, ?, ?, ?)
                """,
                (chunk_id, post_id, post_title, content),
            )
    return len(chunks)


def ensure_fts_synced(db_path: Path | None = None) -> None:
    """Backfill post_chunks_fts if existing post_chunks rows are not yet in FTS5."""
    with get_connection(db_path) as conn:
        chunk_count = conn.execute("SELECT COUNT(*) FROM post_chunks").fetchone()[0]
        fts_count = conn.execute("SELECT COUNT(*) FROM post_chunks_fts").fetchone()[0]
        if chunk_count == fts_count:
            return
        conn.execute("DELETE FROM post_chunks_fts")
        conn.execute(
            """
            INSERT INTO post_chunks_fts (chunk_id, post_id, post_title, content)
            SELECT id, post_id, post_title, content
            FROM post_chunks
            ORDER BY id ASC
            """
        )


def search_fts_trigram(
    terms: list[str],
    limit: int = 20,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Search post_chunks_fts with FTS5 trigram BM25 for terms of length >= 3."""
    valid_terms = [t.replace('"', "").strip() for t in terms if len(t.strip()) >= 3]
    if not valid_terms:
        return []

    fts_query = " OR ".join(f'"{term}"' for term in valid_terms)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT chunk_id, post_id, post_title, content, bm25(post_chunks_fts) AS bm25_score
            FROM post_chunks_fts
            WHERE post_chunks_fts MATCH ?
            ORDER BY bm25_score ASC
            LIMIT ?
            """,
            (fts_query, limit),
        ).fetchall()

    return [
        {
            "chunk_id": int(row["chunk_id"]),
            "post_id": int(row["post_id"]),
            "post_title": row["post_title"],
            "content": row["content"],
            "bm25_score": float(row["bm25_score"]),
        }
        for row in rows
    ]


def list_all_chunks(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, post_id, post_title, chunk_index, content, embedding, updated_at
            FROM post_chunks
            ORDER BY post_id ASC, chunk_index ASC
            """
        ).fetchall()
    return [
        {
            "id": row["id"],
            "post_id": row["post_id"],
            "post_title": row["post_title"],
            "chunk_index": row["chunk_index"],
            "content": row["content"],
            "embedding": json.loads(row["embedding"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def list_all_post_ids(db_path: Path | None = None) -> list[int]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT id FROM posts ORDER BY id ASC").fetchall()
    return [int(row["id"]) for row in rows]


def list_unindexed_post_ids(db_path: Path | None = None) -> list[int]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT p.id
            FROM posts p
            LEFT JOIN post_chunks pc ON pc.post_id = p.id
            WHERE pc.id IS NULL
            ORDER BY p.id ASC
            """
        ).fetchall()
    return [int(row["id"]) for row in rows]


