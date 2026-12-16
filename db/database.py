"""SQLite 연결과 조회·쓰기 함수 (설계 §5.5).

db/는 ai/와 app.py를 import하지 않는다. 그래서 API 키 없이도 게시판 기능과 seed를 단독으로 테스트할 수 있다(§4.2).
SQL 값은 모두 ? 자리표시자로 넘긴다(§6.5).
함수마다 연결을 열고 닫는다. Flask 요청과 MCP tool 호출이 같은 함수를 쓰므로, 연결을 함수 안에 가두면 두 프로세스 모두에서 같은 규칙으로 동작한다.
"""
# --- 풀이: '§5.5', '§4.2' 같은 번호는 이 저장소에 없는 설계 문서의 절 번호다. 코드만 봐서는 내용을 알 수 없다.
# --- 이 파일의 역할: 게시판 DB(SQLite)를 읽고 쓰는 함수를 모두 모아 둔 곳. 다른 모듈은 SQL을 직접 쓰지 않고 여기 함수만 부른다.
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone

import numpy as np

import config

# 한국 시간대(UTC+9). 모든 시각 문자열을 이 시간대로 맞춘다.
SEOUL = timezone(timedelta(hours=9))
# 테이블을 만드는 SQL 파일 경로 (db/schema.sql)
SCHEMA = config.ROOT / "db" / "schema.sql"
TABLES = ["post_tags", "comments", "rag_chunks", "qa_tokens", "qa_cache", "tool_logs", "agent_logs", "tags", "posts"]  # 지우는 순서: 자식 먼저
# --- 풀이: 부모(posts)를 먼저 지우면 자식(comments 등)이 가리키는 글이 사라져 외래 키 오류가 난다. 그래서 자식 테이블을 앞에 둔다.


def now_iso(dt=None):
    """시각 문자열은 이 함수 하나로만 만든다: +09:00, 초 단위 (§5.6). 문자열 비교가 시간 순서와 같아지게 하려는 것."""
    # --- 풀이: '+09:00, 초 단위'로 길이와 형식이 같으면 '2026-12-15T09:00:00+09:00' < '2026-12-15T10:00:00+09:00'처럼
    # --- 글자 비교만으로 시간 순서가 맞는다. 그래서 SQL에서 created_at >= ? 같은 문자열 비교로 기간 검색을 할 수 있다.
    dt = dt or datetime.now(SEOUL)
    # 마이크로초를 버리는 이유: 자릿수가 섞이면 문자열 비교가 시간 순서와 어긋나기 때문
    return dt.astimezone(SEOUL).replace(microsecond=0).isoformat()


# 역할: DB 연결 하나를 연다. 호출한 쪽이 닫아야 한다(보통 closing()이나 _tx()로 감싼다).
# timeout: 다른 프로세스가 쓰는 중이면 최대 DB_BUSY_TIMEOUT_SEC(5초) 기다린다.
def connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=config.DB_BUSY_TIMEOUT_SEC)
    # Row: 결과를 r["title"]처럼 이름으로 꺼낼 수 있게 한다
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # 연결마다 켜야 ON DELETE CASCADE가 동작한다
    # --- 풀이: SQLite는 외래 키 검사가 기본으로 꺼져 있고, 이 설정은 연결이 끊기면 사라진다. 그래서 연결을 열 때마다 켠다.
    return conn


@contextmanager
def _tx():
    """연결 하나를 열어 블록이 끝나면 커밋하고 닫는다. 예외면 롤백한다."""
    # --- 풀이: 바깥 with는 연결을 닫고, 안쪽 'with conn'은 성공하면 commit, 예외면 rollback을 한다. 쓰기 함수는 모두 이것을 쓴다.
    with closing(connect()) as conn:
        with conn:
            yield conn


# 역할: schema.sql로 테이블을 만들고, 예전 DB 파일에 없는 칸이 있으면 추가한다. seed와 앱 시작 때 부른다.
def init_schema():
    with _tx() as conn:
        try:
            conn.execute("PRAGMA journal_mode = WAL")  # Flask와 MCP 서버가 같은 DB를 동시에 읽고 쓸 때 잠금 충돌 완화
        # --- 풀이: WAL은 쓰는 중에도 다른 프로세스가 읽을 수 있게 하는 기록 방식이다. Flask 웹 서버와 MCP 서버가 같은 board.db를 따로 열기 때문에 켠다.
        except sqlite3.DatabaseError:
        # WAL 전환이 안 되는 환경(일부 파일 시스템)이면 기본 모드로 그냥 진행한다
            pass
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        # 기존 board.db 호환 자동 마이그레이션: 새 컬럼이 없으면 안전하게 추가
        # --- 풀이: CREATE TABLE IF NOT EXISTS는 이미 있는 테이블에 새 칸을 추가하지 않는다.
        # --- 그래서 예전에 만든 board.db를 계속 쓰면 author_ip 같은 칸이 없다. PRAGMA table_info로 칸 목록을 보고 없을 때만 ALTER TABLE로 넣는다.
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
        # 인덱스: 캐시 조회(질문 문자열 일치, 글 번호, 토큰)를 테이블 전체를 훑지 않고 찾기 위함
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_cache_norm ON qa_cache(question_norm, embedding_model)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_cache_source ON qa_cache(source_post_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qa_tokens_token ON qa_tokens(token)")


# 역할: 모든 테이블을 지운다. seed가 처음부터 다시 넣을 때만 쓴다.
def drop_all():
    with _tx() as conn:
        for t in TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {t}")  # 테이블 이름은 위 고정 목록에서만 온다
            # --- 풀이: f-string으로 SQL을 만들면 보통 인젝션 위험이 있지만, 여기 t는 사용자 입력이 아니라 위 TABLES 목록 값이라 안전하다는 뜻이다.


def clean_tags(tags):
    """앞뒤 공백·앞의 # 제거, 대소문자만 다른 중복 제거(처음 표기 유지), 최대 5개. 예: [" #RAG", "rag", "임베딩"] → ["RAG", "임베딩"]"""
    # --- 풀이: 대소문자만 다른 태그(RAG, rag)가 따로 생기지 않게 소문자로 비교하고, 화면에는 처음 쓴 표기를 남긴다.
    out, seen = [], set()
    for t in tags or []:
        t = str(t).strip().lstrip("#").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:5]


# 역할: LIKE 검색에서 %와 _가 특수 기호(아무 글자)로 읽히지 않게 앞에 \를 붙인다. 예: '50%' → '50\%'
# 파이썬 문자열에서 "\\"는 백슬래시 1개다. 백슬래시를 먼저 바꿔야 뒤에서 붙인 \가 다시 두 배가 되지 않는다.
def _escape_like(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# 역할: 글 번호 목록을 받아 {글번호: [태그 이름들]}을 돌려준다. 예: [1, 2] → {1: ["RAG"], 2: []}
# 글마다 따로 조회하지 않고 IN (?, ?, ...) 한 번으로 모아 가져온다(글 20개면 조회 20번 → 1번).
def _tags_of(conn, post_ids):
    if not post_ids:
        return {}
    marks = ",".join("?" * len(post_ids))
    # 글 개수만큼 ?를 만든다. 예: 3개 → "?,?,?" (값은 여전히 자리표시자로 넘긴다)
    rows = conn.execute(
        f"SELECT pt.post_id, t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
        f"WHERE pt.post_id IN ({marks}) ORDER BY pt.rowid", post_ids).fetchall()
    # ORDER BY pt.rowid: 태그를 붙인 순서대로 보여 주기 위함
    out = {pid: [] for pid in post_ids}
    for r in rows:
        out[r["post_id"]].append(r["name"])
    return out


def list_posts(q=None, tag=None, days=None, limit=50, now=None):
    """목록 화면과 search_posts tool이 같이 쓰는 검색. 예: list_posts(tag="운영체제", days=7)"""
    # --- 풀이: 이 함수 하나를 목록 화면(app.py)과 MCP search_posts tool이 함께 쓴다. 검색 규칙을 고치면 두 곳이 같이 바뀐다.
    # --- 받는 것: q(검색어), tag(태그 이름), days(최근 N일), limit(최대 개수). 돌려주는 것: 글 목록(본문은 빼고 댓글 수만).
    # SELECT 목록 = 꺼낼 정보. 괄호 안 SELECT COUNT(*)는 글마다 댓글 수를 세어 comment_count로 붙인다.
    sql = ("SELECT p.id, p.title, p.author, p.created_at, "
           "(SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count FROM posts p WHERE 1=1")
    # WHERE 1=1: 항상 참인 조건. 뒤에 붙는 조건이 몇 개든 모두 ' AND ...'로 이어 붙이면 되게 하려는 장치
    params = []
    if q:
        like = "%" + _escape_like(q) + "%"
        sql += " AND (p.title LIKE ? ESCAPE '\\' OR p.body LIKE ? ESCAPE '\\')"
        # ESCAPE '\\': SQL에는 ESCAPE '\'로 전달된다. _escape_like가 붙인 \를 '다음 글자는 진짜 글자'로 읽으라는 뜻
        params += [like, like]
    if tag:
        # EXISTS: 그 글에 이 이름의 태그가 하나라도 붙어 있으면 통과 (태그 테이블을 JOIN해 글이 중복되는 일을 피함)
        sql += (" AND EXISTS (SELECT 1 FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
                "WHERE pt.post_id = p.id AND t.name = ?)")
        params.append(tag)
    if days:
        sql += " AND p.created_at >= ?"
        params.append(now_iso((now or datetime.now(SEOUL)) - timedelta(days=days)))
    # 기준 시각에서 days일을 뺀 시각 이후 글만. now 인자는 테스트가 시각을 고정하려고 넘긴다.
    sql += " ORDER BY p.created_at DESC, p.id DESC LIMIT ?"
    # 같은 시각이면 번호가 큰(나중에 쓴) 글이 위로 오게 p.id DESC를 한 번 더 건다
    params.append(limit)
    with closing(connect()) as conn:
        rows = conn.execute(sql, params).fetchall()
        tags = _tags_of(conn, [r["id"] for r in rows])
    return [{"id": r["id"], "title": r["title"], "author": r["author"], "tags": tags[r["id"]],
             "created_at": r["created_at"], "comment_count": r["comment_count"]} for r in rows]


# 역할: DB 행을 화면·tool이 쓰는 JSON 모양으로 바꾼다.
def post_to_json(row, tags, comments):
    """과제 모양 JSON([과제] 76–90)으로 조립한다."""
    # --- 풀이: '[과제] 76–90'은 과제 문서의 줄 번호를 가리킨다. 과제가 정한 글 JSON 칸(id, title, body, author, tags, comments, created_at)에 맞춘다는 뜻이다.
    return {"id": row["id"], "title": row["title"], "body": row["body"], "author": row["author"], "tags": tags,
            "comments": [{"author": c["author"], "body": c["body"], "created_at": c["created_at"]} for c in comments],
            "created_at": row["created_at"]}


# 역할: 글 하나를 본문·댓글·태그까지 모두 가져온다. 없으면 None.
# 작성자 IP 같은 내부 칸은 post_to_json이 빼므로 바깥에 나가지 않는다.
def get_post(post_id):
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        comments = conn.execute("SELECT * FROM comments WHERE post_id = ? ORDER BY created_at, id", (post_id,)).fetchall()
        # 댓글은 작성 순서. 같은 시각이면 id 순서로 고정해 결과가 매번 같게 한다.
        return post_to_json(row, _tags_of(conn, [post_id])[post_id], comments)


def get_post_with_permissions(post_id, viewer_ip=None):
    """웹 상세 API용: 원 IP는 노출하지 않고 같은 IP 여부(can_delete)와 댓글 id만 덧붙인다."""
    # --- 풀이: 삭제 버튼을 보여 줄지(can_delete)만 알려 주고, 실제 IP 문자열은 응답에 넣지 않는다. 다른 사람의 IP가 화면에 새지 않게 하기 위함이다.
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return None
        comments = conn.execute("SELECT * FROM comments WHERE post_id = ? ORDER BY created_at, id", (post_id,)).fetchall()
        tags = _tags_of(conn, [post_id])[post_id]
    post = post_to_json(row, tags, comments)
    # IP가 비어 있으면(seed 글 등) 누구도 삭제할 수 없다: 빈 값끼리 같다고 판단하지 않도록 bool(… and …)로 먼저 거른다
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


# 역할: 글에 태그를 연결한다. 태그 이름이 처음이면 tags 테이블에 새로 만든다.
# INSERT OR IGNORE: 이미 있는 태그·연결이면 오류 없이 넘어간다.
def _attach_tags(conn, post_id, tags):
    for name in tags:
        conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
        conn.execute("INSERT OR IGNORE INTO post_tags(post_id, tag_id) VALUES (?, ?)", (post_id, tag_id))


def create_post(title, body, author, tags, created_at=None, author_ip=""):
    """글과 태그를 한 트랜잭션으로 저장하고 새 id를 돌려준다. created_at은 seed만 넘긴다."""
    # --- 풀이: created_at을 비우면 지금 시각을 쓴다. seed만 과거 시각을 넣어 '며칠 전 글'을 만든다.
    with _tx() as conn:
        cur = conn.execute("INSERT INTO posts(title, body, author, author_ip, created_at) VALUES (?, ?, ?, ?, ?)",
                           (title, body, author, author_ip or "", created_at or now_iso()))
        _attach_tags(conn, cur.lastrowid, clean_tags(tags))
        return cur.lastrowid


def add_comment(post_id, author, body, created_at=None, author_ip=""):
    """댓글 1행을 넣는다. 글이 없으면 None (외래 키 오류 대신 NOT_FOUND로 답하기 위함)."""
    # --- 풀이: 없는 글 번호로 넣으면 DB가 외래 키 오류를 낸다. 그 전에 글이 있는지 먼저 보고 None을 돌려주면, app.py가 404 NOT_FOUND로 답할 수 있다.
    with _tx() as conn:
        if conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone() is None:
            return None
        created_at = created_at or now_iso()
        cur = conn.execute("INSERT INTO comments(post_id, author, body, author_ip, created_at) VALUES (?, ?, ?, ?, ?)",
                           (post_id, author, body, author_ip or "", created_at))
        # 방금 쓴 사람은 자기 IP로 썼으므로 IP가 있으면 바로 삭제 가능으로 표시
        return {"id": cur.lastrowid, "author": author, "body": body, "created_at": created_at,
                "can_delete": bool(author_ip)}


def delete_post(post_id):
    """댓글·태그 연결·chunk는 ON DELETE CASCADE로 함께 지워진다."""
    # --- 풀이: schema.sql에서 자식 테이블이 ON DELETE CASCADE로 posts를 가리킨다. 그래서 글 한 줄만 지우면 딸린 행도 DB가 지운다(connect()의 foreign_keys = ON이 켜져 있어야 함).
    with _tx() as conn:
        return conn.execute("DELETE FROM posts WHERE id = ?", (post_id,)).rowcount


def delete_post_by_ip(post_id, client_ip):
    """작성 시 기록된 IP와 일치할 때만 게시글을 삭제한다. ('deleted' | 'not_found' | 'forbidden')"""
    # --- 풀이: 로그인 기능이 없어서, 같은 IP에서 쓴 글만 지울 수 있게 하는 간단한 권한 규칙이다. 결과를 문자열로 돌려주면 app.py가 404/403을 나눠 답한다.
    with _tx() as conn:
        row = conn.execute("SELECT author_ip FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            return "not_found"
        # IP 기록이 없는 글(seed)이나 IP를 모르는 요청은 모두 거절한다
        if not client_ip or not row["author_ip"] or row["author_ip"] != client_ip:
            return "forbidden"
        conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        return "deleted"


def delete_comment_by_ip(post_id, comment_id, client_ip):
    """작성 시 기록된 IP와 일치할 때만 댓글을 삭제한다. ('deleted' | 'not_found' | 'forbidden')"""
    with _tx() as conn:
        # post_id도 함께 조건에 넣는다: 다른 글의 댓글 번호로 지우는 일을 막기 위함
        row = conn.execute("SELECT author_ip FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id)).fetchone()
        if row is None:
            return "not_found"
        if not client_ip or not row["author_ip"] or row["author_ip"] != client_ip:
            return "forbidden"
        conn.execute("DELETE FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id))
        return "deleted"


# 역할: 테이블 행 수를 센다. 테이블 이름은 TABLES 목록에 있는 것만 받는다(assert).
def count(table):
    assert table in TABLES
    with closing(connect()) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# 역할: 모든 글 번호를 오름차순으로 (재인덱싱, 캐시 사전 적재에서 쓴다)
def all_post_ids():
    with closing(connect()) as conn:
        return [r[0] for r in conn.execute("SELECT id FROM posts ORDER BY id")]


# 역할: 지금까지 쓰인 태그 이름 전체 (suggest_tags가 '기존 태그 우선'에 쓴다)
def all_tag_names():
    with closing(connect()) as conn:
        return [r[0] for r in conn.execute("SELECT name FROM tags ORDER BY id")]


# 역할: 태그별 글 수. LEFT JOIN이라 글이 0개인 태그도 count 0으로 나온다.
def all_tag_counts():
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT t.name, COUNT(pt.post_id) AS cnt FROM tags t "
            "LEFT JOIN post_tags pt ON pt.tag_id = t.id "
            "GROUP BY t.id ORDER BY cnt DESC, t.name ASC"
        ).fetchall()
        return [{"name": r["name"], "count": r["cnt"]} for r in rows]


# 역할: 대시보드 숫자(전체 글, 최근 글, 댓글, 태그, 인덱싱된 글, 최근 인기 태그 8개)를 한 번에 모은다.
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
        # 글 수 - 인덱싱된 글 수 = RAG 검색에 안 잡히는 글 수 (음수 방지로 max)
        "missing_index_posts": max(0, total_posts - indexed_posts),
        "total_chunks": total_chunks,
        "top_recent_tags": top_tags,
    }


def posts_with_comments(days=None, min_comments=2, limit=20, now=None):
    """댓글이 일정 수 이상 달린 글을 본문·댓글과 함께 가져온다 (운영자 보조 스캔용)."""
    # --- 풀이: analyze_moderation tool이 씀. 먼저 조건에 맞는 글 번호만 뽑고, 그 다음 글마다 get_post로 본문·댓글을 채운다.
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
    # p := ...: 대입하면서 검사하는 문법. 사이에 지워진 글(None)은 빼고 담는다.


# ---------- rag_chunks: 벡터를 쓰고 읽는 함수는 이 한 쌍뿐이다 (dtype을 빠뜨리면 다른 숫자로 읽히기 때문, §5.2) ----------
# --- 풀이: 벡터(숫자 목록)를 DB에 넣으려면 바이트로 바꿔야 한다. float32로 쓰고 float32로 읽어야 같은 숫자가 나온다.
# --- 한쪽을 float64로 바꾸면 오류 없이 엉뚱한 숫자로 읽히므로, 변환 함수를 이 두 개로만 묶어 둔다.
def vec_to_blob(vec):
    return np.asarray(vec, dtype=np.float32).tobytes()


def blob_to_vec(blob):
    return np.frombuffer(blob, dtype=np.float32)


# 역할: 글 하나의 RAG 청크(잘린 글 조각 + 벡터)를 통째로 새것으로 바꾼다.
def replace_chunks(post_id, chunks, vectors, model):
    """그 글의 기존 chunk를 지우고 새 chunk를 넣는다. 한 트랜잭션이라 중간에 실패하면 옛 chunk가 그대로 남는다."""
    with _tx() as conn:
        conn.execute("DELETE FROM rag_chunks WHERE post_id = ?", (post_id,))
        stamp = now_iso()
        # 같은 글의 청크는 같은 updated_at을 받는다 (chunk_stamp가 변경 여부를 판단하는 재료)
        conn.executemany(
            "INSERT INTO rag_chunks(post_id, chunk_index, chunk_text, embedding, embedding_model, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(post_id, i, text, vec_to_blob(v), model, stamp) for i, (text, v) in enumerate(zip(chunks, vectors))])


def chunk_stamp():
    """행렬 캐시가 낡았는지 보는 값. MAX(id)를 더한 이유: updated_at이 초 단위라 같은 초 안의 교체를 놓칠 수 있는데,
    AUTOINCREMENT id는 삽입마다 커지므로 교체가 있으면 반드시 바뀐다."""
    # --- 풀이: rag.py는 모든 청크 벡터를 메모리 행렬로 들고 있다. 이 세 값(개수, 최대 id, 최신 시각) 중 하나라도 달라지면
    # --- 청크가 바뀐 것으로 보고 행렬을 다시 읽는다. 매번 전체를 읽지 않으려는 장치다.
    with closing(connect()) as conn:
        return tuple(conn.execute("SELECT COUNT(*), MAX(id), MAX(updated_at) FROM rag_chunks").fetchone())


# 역할: 모든 청크를 글 제목과 함께 읽는다 (rag.py가 검색용 행렬을 만들 때)
def load_chunks():
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT c.post_id, c.chunk_index, c.chunk_text, c.embedding, p.title FROM rag_chunks c "
            "JOIN posts p ON p.id = c.post_id ORDER BY c.post_id, c.chunk_index").fetchall()


# 역할: {글번호: 청크 개수}
def chunk_count_by_post():
    with closing(connect()) as conn:
        return {r[0]: r[1] for r in conn.execute("SELECT post_id, COUNT(*) FROM rag_chunks GROUP BY post_id")}


# 역할: 청크가 하나도 없는 글 수 = 인덱싱이 실패했거나 아직 안 된 글 수
def posts_without_chunks():
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM posts p WHERE NOT EXISTS (SELECT 1 FROM rag_chunks c WHERE c.post_id = p.id)").fetchone()[0]


# 역할: 저장된 벡터를 만든 임베딩 모델 이름들. 설정의 모델과 다르면 rag.check_index가 전체 재인덱싱한다.
def index_models():
    with closing(connect()) as conn:
        return {r[0] for r in conn.execute("SELECT DISTINCT embedding_model FROM rag_chunks")}


# ---------- 로그 (§4.7) ----------
# --- 풀이: tool_logs는 tool 호출 1번마다 1줄, agent_logs는 Agent 요청 1번마다 1줄을 남긴다.
# 역할: tool 호출 기록 1줄 저장 (mcp_tools.log_call이 부른다). 인자·결과는 부르는 쪽에서 이미 잘라 넘긴다.
def insert_tool_log(trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms):
    with _tx() as conn:
        conn.execute(
            "INSERT INTO tool_logs(trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (trace_id, tool_name, arguments_json, status, error_code, result_summary, duration_ms, now_iso()))


# 역할: Agent 요청 1건의 전체 기록 저장. 목록·딕셔너리 값은 JSON 문자열로 바꿔 넣는다.
def insert_agent_log(trace_id, user_request, request_type, steps, used_tools, final_answer, stop_reason, response):
    with _tx() as conn:
        conn.execute(
            "INSERT INTO agent_logs(trace_id, user_request, request_type, steps_json, used_tools_json, final_answer, "
            "stop_reason, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (trace_id, user_request, request_type, json.dumps(steps, ensure_ascii=False),
             json.dumps(used_tools, ensure_ascii=False), final_answer, stop_reason,
             json.dumps(response, ensure_ascii=False), now_iso()))


# 역할: tool 로그 조회. trace_id를 주면 그 Agent 요청 하나의 호출만.
def tool_logs(trace_id=None):
    with closing(connect()) as conn:
        if trace_id is None:
            return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id")]
        return [dict(r) for r in conn.execute("SELECT * FROM tool_logs WHERE trace_id = ? ORDER BY id", (trace_id,))]


# 역할: 최근 tool 로그 N개 (모니터 화면용, 최신이 위)
def recent_tool_logs(limit=40):
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id DESC LIMIT ?", (limit,))]


# 역할: 최근 Agent 로그 N개 (모니터 화면용, 최신이 위)
def recent_agent_logs(limit=20):
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM agent_logs ORDER BY id DESC LIMIT ?", (limit,))]


# 역할: trace_id 하나의 Agent 로그. 없으면 None.
def agent_log(trace_id):
    with closing(connect()) as conn:
        r = conn.execute("SELECT * FROM agent_logs WHERE trace_id = ?", (trace_id,)).fetchone()
        return dict(r) if r else None


# ---------- 신경망 의미 캐시 + 토큰 역인덱스 (qa_cache / qa_tokens) ----------
# --- 풀이: '신경망 의미 캐시'는 질문 벡터와 답을 저장해 두고 비슷한 질문이 오면 LLM 없이 저장된 답을 돌려주는 qa_cache 테이블이다.
# --- '토큰 역인덱스'는 qa_tokens 테이블: 단어 → 그 단어가 들어간 캐시 번호. 단어로 후보를 빨리 좁히는 데 쓴다.
# 역할: 캐시 1건의 단어 목록을 qa_tokens에 다시 쓴다(지우고 새로 넣기).
# 질문 단어는 가중치 2.0, 답변 단어는 1.0: 질문끼리 겹치는 쪽을 더 중요하게 본다. dict.fromkeys는 순서를 지키며 중복을 뺀다.
def _sync_qa_tokens(conn, cache_id, q_tokens, a_tokens):
    conn.execute("DELETE FROM qa_tokens WHERE cache_id = ?", (cache_id,))
    rows = [(t, cache_id, "q", 2.0) for t in dict.fromkeys(q_tokens)]
    rows += [(t, cache_id, "a", 1.0) for t in dict.fromkeys(a_tokens)]
    if rows:
        conn.executemany(
            "INSERT OR REPLACE INTO qa_tokens(token, cache_id, field, weight) VALUES (?, ?, ?, ?)",
            rows,
        )


# 역할: 질문·답·질문 벡터·단어 목록을 qa_cache에 1건 저장하고 새 번호를 돌려준다.
# ref_ids: 이 답이 참고한 글 번호들. 나중에 그 글이 바뀌면 이 캐시를 지우는 데 쓴다.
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
        # 글에서 미리 만든 캐시(source_post_id)는 글마다 1건만 유지: 옛것을 지우고 새로 넣는다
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


# 역할: 백그라운드 LLM이 만든 짧은 요약으로 캐시를 고치고 distilled=1(정리 끝)로 표시한다.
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
    # --- 풀이: 글이 바뀌면 그 글을 근거로 한 캐시 답은 낡는다. 지울 대상 3가지: 그 글에서 만든 캐시, 목록 요약 캐시, 그 글을 참고한 캐시.
    # --- 나머지 캐시는 남겨서 다른 질문의 빠른 답은 그대로 쓴다.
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
            # ref_post_ids_json이 깨진 JSON이면 그 행은 건너뛴다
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
    # --- 풀이: 새 글이 생기면 '목록 요약'만 낡는다. 개별 질문의 캐시 답은 새 글과 무관하므로 남긴다.
    with _tx() as conn:
        return conn.execute("DELETE FROM qa_cache WHERE question LIKE '[게시판목록요약]%'").rowcount


def delete_qa_cache(cache_id):
    """특정 빠른 답변 캐시 1건을 삭제한다 (qa_tokens 역인덱스도 ON DELETE CASCADE로 함께 제거)."""
    # --- 풀이: qa_tokens가 qa_cache를 ON DELETE CASCADE로 가리켜서, 캐시 1건을 지우면 그 단어 행도 DB가 함께 지운다.
    with _tx() as conn:
        return conn.execute("DELETE FROM qa_cache WHERE id = ?", (cache_id,)).rowcount


# 역할: 캐시가 쓰였을 때 적중 횟수를 1 올린다 (인기 캐시를 후보로 먼저 고르는 데 쓴다)
def touch_qa_cache_hit(cache_id):
    with _tx() as conn:
        conn.execute("UPDATE qa_cache SET hit_count = hit_count + 1, updated_at = ? WHERE id = ?", (now_iso(), cache_id))


def find_qa_cache_exact(question_norm, model):
    """0ms 완전 일치 조회 (B-Tree 인덱스, 임베딩 API 호출 0회)."""
    # --- 풀이: '0ms'는 측정값이 아니라 'API를 부르지 않는다'는 뜻의 과장 표현이다. 실제로는 DB 조회 1번이 든다.
    # --- 'B-Tree 인덱스'는 init_schema의 idx_qa_cache_norm을 말한다. 정규화한 질문 문자열이 같은 캐시를 인덱스로 바로 찾는다.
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
    # --- 풀이: 'O(log N)'은 인덱스(idx_qa_tokens_token)로 단어를 찾는다는 뜻이다. 실제 비용은 단어 수와 겹치는 행 수에 따라 달라지며 측정하지 않았다.
    # --- 질문 단어 최대 24개와 겹치는 캐시를 가중치 합(tok_score)이 큰 순서로 limit개만 돌려준다.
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
    # --- 풀이: '의역 질문'은 뜻은 같은데 단어가 안 겹치는 질문(예: '스레드 차이' vs '쓰레드랑 뭐가 달라'). 단어로는 못 찾으니 많이 쓰인 캐시를 벡터 비교 후보에 더한다.
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT id, source_post_id, question, question_tokens, answer_tokens, question_embedding, "
            "quick_summary, answer, references_json, distilled, hit_count, updated_at "
            "FROM qa_cache WHERE embedding_model = ? ORDER BY hit_count DESC, id DESC LIMIT ?",
            (model, limit),
        ).fetchall()


# 역할: 글 하나의 청크와 벡터 (prewarm_post_qa가 글 평균 벡터를 만들 때)
def load_post_chunks(post_id):
    with closing(connect()) as conn:
        return conn.execute(
            "SELECT chunk_index, chunk_text, embedding, embedding_model FROM rag_chunks WHERE post_id = ? ORDER BY chunk_index",
            (post_id,),
        ).fetchall()


# 역할: 화면용 캐시 목록. JSON 문자열 칸을 목록으로 풀어서 돌려준다.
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


# 역할: 캐시 통계 (전체 건수, 적중 합계, LLM 정리된 건수, 역인덱스 단어 행 수). COALESCE는 행이 0개일 때 NULL 대신 0을 쓰게 한다.
def qa_cache_stats():
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(hit_count), 0) AS hits, COALESCE(SUM(distilled), 0) AS distilled FROM qa_cache"
        ).fetchone()
        tok_count = conn.execute("SELECT COUNT(*) FROM qa_tokens").fetchone()[0]
        return {"entries": row["total"], "hits": row["hits"], "distilled": row["distilled"], "indexed_tokens": tok_count}
