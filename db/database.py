"""SQLite 연결과 조회·쓰기 함수 (설계 §5.5).

db/는 ai/와 app.py를 import하지 않는다. 그래서 API 키 없이도 게시판 기능과 seed를 단독으로 테스트할 수 있다(§4.2).
SQL 값은 모두 ? 자리표시자로 넘긴다(§6.5).
함수마다 연결을 열고 닫는다. Flask 요청과 MCP tool 호출이 같은 함수를 쓰므로, 연결을 함수 안에 가두면 두 프로세스 모두에서 같은 규칙으로 동작한다.
"""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone

import numpy as np

import config

SEOUL = timezone(timedelta(hours=9))
SCHEMA = config.ROOT / "db" / "schema.sql"
TABLES = ["post_tags", "comments", "rag_chunks", "qa_tokens", "qa_cache", "tool_logs", "agent_logs", "tags", "posts"]  # 지우는 순서: 자식 먼저


def now_iso(dt=None):
    """시각 문자열은 이 함수 하나로만 만든다: +09:00, 초 단위 (§5.6). 문자열 비교가 시간 순서와 같아지게 하려는 것."""
    dt = dt or datetime.now(SEOUL)
    return dt.astimezone(SEOUL).replace(microsecond=0).isoformat()


def connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=config.DB_BUSY_TIMEOUT_SEC)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # 연결마다 켜야 ON DELETE CASCADE가 동작한다
    return conn


@contextmanager
def _tx():
    """연결 하나를 열어 블록이 끝나면 커밋하고 닫는다. 예외면 롤백한다."""
    with closing(connect()) as conn:
        with conn:
            yield conn


def init_schema():
    with _tx() as conn:
        try:
            conn.execute("PRAGMA journal_mode = WAL")  # Flask와 MCP 서버가 같은 DB를 동시에 읽고 쓸 때 잠금 충돌 완화
        except sqlite3.DatabaseError:
            pass
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        # 기존 board.db 호환 자동 마이그레이션: 새 컬럼이 없으면 안전하게 추가
        for table in ("posts", "comments"):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "author_ip" not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN author_ip TEXT NOT NULL DEFAULT ''")
        qa_cols = {r["name"] for r in conn.execute("PRAGMA table_info(qa_cache)").fetchall()}
        qa_migrations = [
            ("source_post_id", "INTEGER REFERENCES posts(id) ON DELETE CASCADE"),
            ("question_norm", "TEXT NOT NULL DEFAULT ''"),
            ("question_tokens", "TEXT NOT NULL DEFAULT '[]'"),
            ("answer_tokens", "TEXT NOT NULL DEFAULT '[]'"),
            ("ref_post_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
        ]
        for col, ddl in qa_migrations:
            if col not in qa_cols:
                conn.execute(f"ALTER TABLE qa_cache ADD COLUMN {col} {ddl}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_cache_norm ON qa_cache(question_norm, embedding_model)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_cache_source ON qa_cache(source_post_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_tokens_token ON qa_tokens(token)")


def drop_all():
    with _tx() as conn:
        for t in TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {t}")  # 테이블 이름은 위 고정 목록에서만 온다


def clean_tags(tags):
    """앞뒤 공백·앞의 # 제거, 대소문자만 다른 중복 제거(처음 표기 유지), 최대 5개. 예: [" #RAG", "rag", "임베딩"] → ["RAG", "임베딩"]"""
    out, seen = [], set()
    for t in tags or []:
        t = str(t).strip().lstrip("#").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:5]


def _escape_like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _tags_of(conn, post_ids):
    if not post_ids:
        return {}
    marks = ",".join("?" * len(post_ids))
    rows = conn.execute(
        f"SELECT pt.post_id, t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
        f"WHERE pt.post_id IN ({marks}) ORDER BY pt.rowid", post_ids).fetchall()
    out = {pid: [] for pid in post_ids}
    for r in rows:
        out[r["post_id"]].append(r["name"])
    return out


def list_posts(q=None, tag=None, days=None, limit=50, now=None):
    """목록 화면과 search_posts tool이 같이 쓰는 검색. 예: list_posts(tag="운영체제", days=7)"""
    sql = ("SELECT p.id, p.title, p.author, p.created_at, "
           "(SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count FROM posts p WHERE 1=1")
    params = []
    if q:
        like = "%" + _escape_like(q) + "%"
        sql += " AND (p.title LIKE ? ESCAPE '\\' OR p.body LIKE ? ESCAPE '\\')"
        params += [like, like]
    if tag:
        sql += (" AND EXISTS (SELECT 1 FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
                "WHERE pt.post_id = p.id AND t.name = ?)")
        params.append(tag)
    if days:
        sql += " AND p.created_at >= ?"
        params.append(now_iso((now or datetime.now(SEOUL)) - timedelta(days=days)))
    sql += " ORDER BY p.created_at DESC, p.id DESC LIMIT ?"
    params.append(limit)
    with closing(connect()) as conn:
        rows = conn.execute(sql, params).fetchall()
        tags = _tags_of(conn, [r["id"] for r in rows])
    return [{"id": r["id"], "title": r["title"], "author": r["author"], "tags": tags[r["id"]],
             "created_at": r["created_at"], "comment_count": r["comment_count"]} for r in rows]


def post_to_json(row, tags, comments):
    """과제 모양 JSON([과제] 76–90)으로 조립한다."""
    return {"id": row["id"], "title": row["title"], "body": row["body"], "author": row["author"], "tags": tags,
            "comments": [{"author": c["author"], "body": c["body"], "created_at": c["created_at"]} for c in comments],
            "created_at": row["created_at"]}


def get_post(post_id):
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        comments = conn.execute("SELECT * FROM comments WHERE post_id = ? ORDER BY created_at, id", (post_id,)).fetchall()
        return post_to_json(row, _tags_of(conn, [post_id])[post_id], comments)


def get_post_with_permissions(post_id, viewer_ip=None):
    """웹 상세 API용: 원 IP는 노출하지 않고 같은 IP 여부(can_delete)와 댓글 id만 덧붙인다."""
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        comments = conn.execute("SELECT * FROM comments WHERE post_id = ? ORDER BY created_at, id", (post_id,)).fetchall()
        tags = _tags_of(conn, [post_id])[post_id]
    post = post_to_json(row, tags, comments)
    post["can_delete"] = bool(viewer_ip and row["author_ip"] and viewer_ip == row["author_ip"])
    post["comments"] = [
        {
            "id": c["id"],
            "author": c["author"],
            "body": c["body"],
            "created_at": c["created_at"],
            "can_delete": bool(viewer_ip and c["author_ip"] and viewer_ip == c["author_ip"]),
        }
        for c in comments
    ]
    return post


def _attach_tags(conn, post_id, tags):
    for name in tags:
        conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        conn.execute("INSERT OR IGNORE INTO post_tags(post_id, tag_id) VALUES (?, ?)", (post_id, tag_id))


def create_post(title, body, author, tags, created_at=None, author_ip=""):
    """글과 태그를 한 트랜잭션으로 저장하고 새 id를 돌려준다. created_at은 seed만 넘긴다."""
    with _tx() as conn:
        cur = conn.execute("INSERT INTO posts(title, body, author, author_ip, created_at) VALUES (?, ?, ?, ?, ?)",
                           (title, body, author, author_ip or "", created_at or now_iso()))
        _attach_tags(conn, cur.lastrowid, clean_tags(tags))
        return cur.lastrowid


def add_comment(post_id, author, body, created_at=None, author_ip=""):
    """댓글 1행을 넣는다. 글이 없으면 None (외래 키 오류 대신 NOT_FOUND로 답하기 위함)."""
    with _tx() as conn:
        if conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone() is None:
            return None
        created_at = created_at or now_iso()
        cur = conn.execute("INSERT INTO comments(post_id, author, body, author_ip, created_at) VALUES (?, ?, ?, ?, ?)",
                           (post_id, author, body, author_ip or "", created_at))
        return {"id": cur.lastrowid, "author": author, "body": body, "created_at": created_at,
                "can_delete": bool(author_ip)}


def delete_post(post_id):
    """댓글·태그 연결·chunk는 ON DELETE CASCADE로 함께 지워진다."""
    with _tx() as conn:
        return conn.execute("DELETE FROM posts WHERE id = ?", (post_id,)).rowcount


def delete_post_by_ip(post_id, client_ip):
    """작성 시 기록된 IP와 일치할 때만 게시글을 삭제한다. ('deleted' | 'not_found' | 'forbidden')"""
    with _tx() as conn:
        row = conn.execute("SELECT author_ip FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return "not_found"
        if not client_ip or not row["author_ip"] or row["author_ip"] != client_ip:
            return "forbidden"
        conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        return "deleted"


def delete_comment_by_ip(post_id, comment_id, client_ip):
    """작성 시 기록된 IP와 일치할 때만 댓글을 삭제한다. ('deleted' | 'not_found' | 'forbidden')"""
    with _tx() as conn:
        row = conn.execute("SELECT author_ip FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id)).fetchone()
        if row is None:
            return "not_found"
        if not client_ip or not row["author_ip"] or row["author_ip"] != client_ip:
            return "forbidden"
        conn.execute("DELETE FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id))
        return "deleted"


def count(table):
    assert table in TABLES
    with closing(connect()) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def all_post_ids():
    with closing(connect()) as conn:
        return [r[0] for r in conn.execute("SELECT id FROM posts ORDER BY id")]


def all_tag_names():
    with closing(connect()) as conn:
        return [r[0] for r in conn.execute("SELECT name FROM tags ORDER BY id")]


def all_tag_counts():
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT t.name, COUNT(pt.post_id) AS cnt FROM tags t "
            "LEFT JOIN post_tags pt ON pt.tag_id = t.id "
            "GROUP BY t.id ORDER BY cnt DESC, t.name ASC"
        ).fetchall()
        return [{"name": r["name"], "count": r["cnt"]} for r in rows]


def board_stats(days=7, now=None):
    cutoff = now_iso((now or datetime.now(SEOUL)) - timedelta(days=days))
    with closing(connect()) as conn:
        total_posts = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        recent_posts = conn.execute("SELECT COUNT(*) FROM posts WHERE created_at >= ?", (cutoff,)).fetchone()[0]
        total_comments = conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        total_tags = conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
        indexed_posts = conn.execute("SELECT COUNT(DISTINCT post_id) FROM rag_chunks").fetchone()[0]
        total_chunks = conn.execute("SELECT COUNT(*) FROM rag_chunks").fetchone()[0]
        top_tags = [
            {"name": r["name"], "count": r["cnt"]}
            for r in conn.execute(
                "SELECT t.name, COUNT(*) AS cnt FROM post_tags pt "
                "JOIN tags t ON t.id = pt.tag_id JOIN posts p ON p.id = pt.post_id "
                "WHERE p.created_at >= ? GROUP BY t.id ORDER BY cnt DESC, t.name ASC LIMIT 8",
                (cutoff,),
            ).fetchall()
        ]
    return {
        "total_posts": total_posts,
        "recent_posts": recent_posts,
        "recent_days": days,
        "total_comments": total_comments,
        "total_tags": total_tags,
        "indexed_posts": indexed_posts,
        "missing_index_posts": max(0, total_posts - indexed_posts),
        "total_chunks": total_chunks,
        "top_recent_tags": top_tags,
    }


def posts_with_comments(days=None, min_comments=2, limit=20, now=None):
    """댓글이 일정 수 이상 달린 글을 본문·댓글과 함께 가져온다 (운영자 보조 스캔용)."""
    sql = (
        "SELECT p.id FROM posts p "
        "WHERE (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) >= ?"
    )
    params = [min_comments]
    if days:
        sql += " AND p.created_at >= ?"
        params.append(now_iso((now or datetime.now(SEOUL)) - timedelta(days=days)))
    sql += " ORDER BY p.created_at DESC, p.id DESC LIMIT ?"
    params.append(limit)
    with closing(connect()) as conn:
        ids = [r["id"] for r in conn.execute(sql, params).fetchall()]
    return [p for pid in ids if (p := get_post(pid)) is not None]


# ---------- rag_chunks: 벡터를 쓰고 읽는 함수는 이 한 쌍뿐이다 (dtype을 빠뜨리면 다른 숫자로 읽히기 때문, §5.2) ----------
def vec_to_blob(vec):
    return np.asarray(vec, dtype=np.float32).tobytes()


def blob_to_vec(blob):
    return np.frombuffer(blob, dtype=np.float32)


def replace_chunks(post_id, chunks, vectors, model):
    """그 글의 기존 chunk를 지우고 새 chunk를 넣는다. 한 트랜잭션이라 중간에 실패하면 옛 chunk가 그대로 남는다."""
    with _tx() as conn:
        conn.execute("DELETE FROM rag_chunks WHERE post_id = ?", (post_id,))
        stamp = now_iso()
        conn.executemany(
            "INSERT INTO rag_chunks(post_id, chunk_index, chunk_text, embedding, embedding_model, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(post_id, i, text, vec_to_blob(v), model, stamp) for i, (text, v) in enumerate(zip(chunks, vectors))])


def chunk_stamp():
    """행렬 캐시가 낡았는지 보는 값. MAX(id)를 더한 이유: updated_at이 초 단위라 같은 초 안의 교체를 놓칠 수 있는데,
    AUTOINCREMENT id는 삽입마다 커지므로 교체가 있으면 반드시 바뀐다."""
    with closing(connect()) as conn:
        return tuple(conn.execute("SELECT COUNT(*), MAX(id), MAX(updated_at) FROM rag_chunks").fetchone())


def load_chunks():
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT c.post_id, c.chunk_index, c.chunk_text, c.embedding, p.title FROM rag_chunks c "
            "JOIN posts p ON p.id = c.post_id ORDER BY c.post_id, c.chunk_index").fetchall()


def chunk_count_by_post():
    with closing(connect()) as conn:
        return {r[0]: r[1] for r in conn.execute("SELECT post_id, COUNT(*) FROM rag_chunks GROUP BY post_id")}


def posts_without_chunks():
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM posts p WHERE NOT EXISTS (SELECT 1 FROM rag_chunks c WHERE c.post_id = p.id)").fetchone()[0]


def index_models():
    with closing(connect()) as conn:
        return {r[0] for r in conn.execute("SELECT DISTINCT embedding_model FROM rag_chunks")}


# ---------- 로그 (§4.7) ----------
def insert_tool_log(trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms):
    with _tx() as conn:
        conn.execute(
            "INSERT INTO tool_logs(trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms, now_iso()))


def insert_agent_log(trace_id, user_request, request_type, steps, used_tools, final_answer, stop_reason, response):
    with _tx() as conn:
        conn.execute(
            "INSERT INTO agent_logs(trace_id, user_request, request_type, steps_json, used_tools_json, final_answer, "
            "stop_reason, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (trace_id, user_request, request_type, json.dumps(steps, ensure_ascii=False),
             json.dumps(used_tools, ensure_ascii=False), final_answer, stop_reason,
             json.dumps(response, ensure_ascii=False), now_iso()))


def tool_logs(trace_id=None):
    with closing(connect()) as conn:
        if trace_id is None:
            return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id")]
        return [dict(r) for r in conn.execute("SELECT * FROM tool_logs WHERE trace_id = ? ORDER BY id", (trace_id,))]


def recent_tool_logs(limit=40):
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id DESC LIMIT ?", (limit,))]


def recent_agent_logs(limit=20):
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM agent_logs ORDER BY id DESC LIMIT ?", (limit,))]


def agent_log(trace_id):
    with closing(connect()) as conn:
        r = conn.execute("SELECT * FROM agent_logs WHERE trace_id = ?", (trace_id,)).fetchone()
        return dict(r) if r else None


# ---------- 신경망 의미 캐시 + 토큰 역인덱스 (qa_cache / qa_tokens) ----------
def _sync_qa_tokens(conn, cache_id, q_tokens, a_tokens):
    conn.execute("DELETE FROM qa_tokens WHERE cache_id = ?", (cache_id,))
    rows = [(t, cache_id, "q", 2.0) for t in dict.fromkeys(q_tokens)]
    rows += [(t, cache_id, "a", 1.0) for t in dict.fromkeys(a_tokens)]
    if rows:
        conn.executemany(
            "INSERT OR REPLACE INTO qa_tokens(token, cache_id, field, weight) VALUES (?, ?, ?, ?)",
            rows,
        )


def insert_qa_cache(question, vec, model, quick_summary, answer, references, board_stamp="",
                    distilled=0, question_norm="", q_tokens=None, a_tokens=None,
                    source_post_id=None, ref_post_ids=None):
    stamp = now_iso()
    q_tokens = list(q_tokens or [])
    a_tokens = list(a_tokens or [])
    ref_ids = sorted({int(x) for x in (ref_post_ids if ref_post_ids is not None else
                      [r["post_id"] for r in (references or []) if "post_id" in r])})
    with _tx() as conn:
        if source_post_id is not None:
            conn.execute("DELETE FROM qa_cache WHERE source_post_id = ?", (source_post_id,))
        cur = conn.execute(
            "INSERT INTO qa_cache(source_post_id, question, question_norm, question_tokens, answer_tokens, "
            "question_embedding, embedding_model, quick_summary, answer, references_json, ref_post_ids_json, "
            "board_stamp, distilled, hit_count, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (source_post_id, question, question_norm,
             json.dumps(q_tokens, ensure_ascii=False), json.dumps(a_tokens, ensure_ascii=False),
             vec_to_blob(vec), model, quick_summary, answer,
             json.dumps(references, ensure_ascii=False), json.dumps(ref_ids, ensure_ascii=False),
             board_stamp, int(distilled), stamp, stamp),
        )
        cid = cur.lastrowid
        _sync_qa_tokens(conn, cid, q_tokens, a_tokens)
        return cid


def update_qa_cache_summary(cache_id, quick_summary, a_tokens=None):
    with _tx() as conn:
        if a_tokens is not None:
            row = conn.execute("SELECT question_tokens FROM qa_cache WHERE id = ?", (cache_id,)).fetchone()
            conn.execute(
                "UPDATE qa_cache SET quick_summary = ?, answer_tokens = ?, distilled = 1, updated_at = ? WHERE id = ?",
                (quick_summary, json.dumps(list(a_tokens), ensure_ascii=False), now_iso(), cache_id),
            )
            if row:
                _sync_qa_tokens(conn, cache_id, json.loads(row["question_tokens"] or "[]"), a_tokens)
        else:
            conn.execute(
                "UPDATE qa_cache SET quick_summary = ?, distilled = 1, updated_at = ? WHERE id = ?",
                (quick_summary, now_iso(), cache_id),
            )


def invalidate_qa_cache_for_post(post_id):
    """특정 게시글이 변경·삭제될 때 전체 캐시를 비우지 않고 그 글과 관련된 행만 선택 무효화한다."""
    with _tx() as conn:
        rows = conn.execute(
            "SELECT id, source_post_id, ref_post_ids_json, question FROM qa_cache"
        ).fetchall()
        to_delete = []
        for r in rows:
            if r["source_post_id"] == post_id:
                to_delete.append(r["id"])
                continue
            if r["question"].startswith("[게시판목록요약]"):
                to_delete.append(r["id"])
                continue
            try:
                if post_id in json.loads(r["ref_post_ids_json"] or "[]"):
                    to_delete.append(r["id"])
            except ValueError:
                pass
        if to_delete:
            marks = ",".join("?" * len(to_delete))
            conn.execute(f"DELETE FROM qa_cache WHERE id IN ({marks})", to_delete)
        return len(to_delete)


def invalidate_board_summary_cache():
    """새 글 작성 시 목록 요약 캐시만 선택 무효화 (기존 개별 Q&A 캐시는 유지)."""
    with _tx() as conn:
        return conn.execute("DELETE FROM qa_cache WHERE question LIKE '[게시판목록요약]%'").rowcount


def delete_qa_cache(cache_id):
    """특정 빠른 답변 캐시 1건을 삭제한다 (qa_tokens 역인덱스도 ON DELETE CASCADE로 함께 제거)."""
    with _tx() as conn:
        return conn.execute("DELETE FROM qa_cache WHERE id = ?", (cache_id,)).rowcount


def touch_qa_cache_hit(cache_id):
    with _tx() as conn:
        conn.execute("UPDATE qa_cache SET hit_count = hit_count + 1, updated_at = ? WHERE id = ?", (now_iso(), cache_id))


def find_qa_cache_exact(question_norm, model):
    """0ms 완전 일치 조회 (B-Tree 인덱스, 임베딩 API 호출 0회)."""
    if not question_norm:
        return None
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT id, source_post_id, question, question_tokens, answer_tokens, question_embedding, "
            "quick_summary, answer, references_json, distilled, hit_count, updated_at "
            "FROM qa_cache WHERE question_norm = ? AND embedding_model = ? ORDER BY id DESC LIMIT 1",
            (question_norm, model),
        ).fetchone()


def find_qa_cache_candidates_by_tokens(tokens, model, limit=32):
    """O(log N) 역인덱스(qa_tokens) 조회로 상위 K개 후보만 추려 전체 스캔을 방지한다."""
    tokens = list(dict.fromkeys(tokens))[:24]
    if not tokens:
        return []
    marks = ",".join("?" * len(tokens))
    sql = (
        "SELECT c.id, c.source_post_id, c.question, c.question_tokens, c.answer_tokens, c.question_embedding, "
        "c.quick_summary, c.answer, c.references_json, c.distilled, c.hit_count, c.updated_at, "
        "SUM(t.weight) AS tok_score "
        "FROM qa_tokens t JOIN qa_cache c ON c.id = t.cache_id "
        f"WHERE t.token IN ({marks}) AND c.embedding_model = ? "
        "GROUP BY c.id ORDER BY tok_score DESC, c.hit_count DESC LIMIT ?"
    )
    with closing(connect()) as conn:
        return conn.execute(sql, [*tokens, model, limit]).fetchall()


def load_recent_qa_cache_for_rerank(model, limit=32):
    """토큰이 전혀 안 겹치는 의역 질문(paraphrase) 보완용 상위 인기/최신 캐시 소량 조회."""
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT id, source_post_id, question, question_tokens, answer_tokens, question_embedding, "
            "quick_summary, answer, references_json, distilled, hit_count, updated_at "
            "FROM qa_cache WHERE embedding_model = ? ORDER BY hit_count DESC, id DESC LIMIT ?",
            (model, limit),
        ).fetchall()


def load_post_chunks(post_id):
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT chunk_index, chunk_text, embedding, embedding_model FROM rag_chunks WHERE post_id = ? ORDER BY chunk_index",
            (post_id,),
        ).fetchall()


def recent_qa_cache(limit=12):
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT id, source_post_id, question, question_tokens, answer_tokens, quick_summary, "
            "references_json, distilled, hit_count, created_at, updated_at "
            "FROM qa_cache ORDER BY hit_count DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [{
        "id": r["id"],
        "source_post_id": r["source_post_id"],
        "question": r["question"],
        "question_tokens": json.loads(r["question_tokens"] or "[]"),
        "answer_tokens": json.loads(r["answer_tokens"] or "[]"),
        "quick_summary": r["quick_summary"],
        "references": json.loads(r["references_json"]),
        "distilled": bool(r["distilled"]),
        "hit_count": r["hit_count"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    } for r in rows]


def qa_cache_stats():
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(hit_count), 0) AS hits, COALESCE(SUM(distilled), 0) AS distilled FROM qa_cache"
        ).fetchone()
        tok_count = conn.execute("SELECT COUNT(*) FROM qa_tokens").fetchone()[0]
        return {"entries": row["total"], "hits": row["hits"], "distilled": row["distilled"], "indexed_tokens": tok_count}
