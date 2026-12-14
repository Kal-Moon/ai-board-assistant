"""웹 층 (설계 §6 + 고도화 API: 유사글 추천, MCP 워크벤치, 실행 로그 모니터, 의미 검색).

실행: python app.py   (먼저 python -m db.seed && python -m ai.rag --reindex)
요청 처리는 handle_* 일반 함수에 있고, Flask는 create_app() 안에서만 연결한다.
오류 응답 모양은 하나다: {ok: false, error_code, message, field?}
"""
import json
import logging
import sys

import config
from ai import agent, llm_client, mcp_tools, rag
from db import database

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status, self.code, self.field = status, code, field

    def body(self):
        out = {"ok": False, "error_code": self.code, "message": str(self)}
        if self.field:
            out["field"] = self.field
        return out


def bad(field, message):
    return ApiError(400, "VALIDATION_ERROR", message, field)


# ---------- 입력 검증 (신뢰 경계) ----------
def req_str(data, name, lo, hi, required=True):
    value = data.get(name)
    if value is None or (isinstance(value, str) and not value.strip() and not required):
        if required:
            raise bad(name, f"{name}는 필수입니다")
        return None
    if not isinstance(value, str):
        raise bad(name, f"{name}는 문자열이어야 합니다")
    value = value.strip()
    if not lo <= len(value) <= hi:
        raise bad(name, f"{name}는 {lo}~{hi}자여야 합니다 (받은 길이: {len(value)})")
    return value


def req_int(value, name, lo, hi):
    """쿼리 문자열("7")과 JSON 정수(7)를 둘 다 받는다. bool은 거른다 (True가 1로 통과하지 않게)."""
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.strip().removeprefix("-").isdecimal():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise bad(name, f"{name}는 {lo}~{hi} 사이의 정수여야 합니다")
    return value


def json_object(data):
    if not isinstance(data, dict):
        raise bad(None, "JSON 객체 본문이 필요합니다")
    return data


def ensure_llm():
    try:
        llm_client.require_backend()
    except llm_client.LLMNotConfigured as e:
        raise ApiError(503, "LLM_NOT_CONFIGURED", str(e)) from e


def normalize_ip(raw):
    ip = (raw or "").split(",")[0].strip()
    if ip in ("::1", "::ffff:127.0.0.1"):
        return "127.0.0.1"
    if ip.startswith("::ffff:"):
        return ip[7:]
    return ip


def reindex(post_id):
    # 글은 이미 저장됐으므로 인덱싱이 어떤 이유로 실패해도 201을 준다 (§2.4). 실패는 index_status로 알린다
    try:
        return rag.index_post(post_id)
    except Exception:
        log.exception("index_post(%s) 실패", post_id)
        return "failed"


# ---------- 필수 API 6개 (§6.2) ----------
def handle_list_posts(args):
    q = (args.get("q") or "").strip()[:100] or None
    tag = (args.get("tag") or "").strip()[:20] or None
    days = req_int(args.get("days"), "days", 1, 365)
    limit = req_int(args.get("limit"), "limit", 1, 100) or 50
    semantic = str(args.get("semantic") or "").lower() in ("1", "true", "yes")
    if semantic and q:
        ensure_llm()
        try:
            hits = rag.search(q, top_k=min(limit, 10))
        except rag.IndexMismatch as e:
            raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
        except llm_client.LLMError as e:
            raise ApiError(502, "LLM_ERROR", f"의미 검색 실패: {e}") from e
        by_id = {p["id"]: p for p in database.list_posts(tag=tag, days=days, limit=200)}
        ranked = []
        for h in hits:
            post = by_id.get(h["post_id"])
            if post:
                ranked.append({**post, "score": h["score"], "lexical_score": h.get("lexical_score", 0.0)})
        return 200, {"posts": ranked[:limit], "mode": "semantic"}
    return 200, {"posts": database.list_posts(q=q, tag=tag, days=days, limit=limit)}


def handle_get_post(post_id, client_ip=None):
    post = database.get_post_with_permissions(post_id, viewer_ip=normalize_ip(client_ip))
    if post is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    return 200, post


def handle_create_post(data, client_ip=""):
    data = json_object(data)
    title = req_str(data, "title", 2, 100)
    body = req_str(data, "body", 5, 5000)
    author = req_str(data, "author", 1, 30)
    tags = data.get("tags") or []
    if not isinstance(tags, list) or len(tags) > 5:
        raise bad("tags", "tags는 0~5개의 목록이어야 합니다")
    for t in tags:
        if not isinstance(t, str) or not 1 <= len(t.strip().lstrip("#").strip()) <= 20:
            raise bad("tags", "태그 하나는 1~20자 문자열이어야 합니다")
    ip = normalize_ip(client_ip)
    post_id = database.create_post(title, body, author, tags, author_ip=ip)
    idx_status = reindex(post_id)
    database.invalidate_board_summary_cache()  # 목록 요약만 선택 무효화 (다른 글 Q&A 캐시는 유지)
    if idx_status == "ok":
        rag.schedule_post_qa_prewarm(post_id, llm_distill=False)
    return 201, {"post": database.get_post_with_permissions(post_id, viewer_ip=ip), "index_status": idx_status}


def handle_add_comment(post_id, data, client_ip=""):
    data = json_object(data)
    author = req_str(data, "author", 1, 30)
    body = req_str(data, "body", 1, 2000)
    comment = database.add_comment(post_id, author, body, author_ip=normalize_ip(client_ip))
    if comment is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    idx_status = reindex(post_id)
    database.invalidate_qa_cache_for_post(post_id)  # 이 글과 연관된 캐시만 선택 무효화
    if idx_status == "ok":
        rag.schedule_post_qa_prewarm(post_id, llm_distill=True)
    return 201, {"comment": comment, "index_status": idx_status}


def handle_delete_post(post_id, client_ip=""):
    outcome = database.delete_post_by_ip(post_id, normalize_ip(client_ip))
    if outcome == "not_found":
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    if outcome == "forbidden":
        raise ApiError(403, "FORBIDDEN", "같은 IP에서 작성한 게시글만 삭제할 수 있습니다")
    database.invalidate_qa_cache_for_post(post_id)
    return 200, {"ok": True, "deleted_post_id": post_id}


def handle_delete_comment(post_id, comment_id, client_ip=""):
    outcome = database.delete_comment_by_ip(post_id, comment_id, normalize_ip(client_ip))
    if outcome == "not_found":
        raise ApiError(404, "NOT_FOUND", f"{comment_id}번 댓글이 없습니다")
    if outcome == "forbidden":
        raise ApiError(403, "FORBIDDEN", "같은 IP에서 작성한 댓글만 삭제할 수 있습니다")
    idx_status = reindex(post_id)
    database.invalidate_qa_cache_for_post(post_id)
    if idx_status == "ok":
        rag.schedule_post_qa_prewarm(post_id, llm_distill=True)
    return 200, {"ok": True, "deleted_comment_id": comment_id, "index_status": idx_status}


def handle_rag_ask(data):
    data = json_object(data)
    question = req_str(data, "question", 2, 500)
    top_k = req_int(data.get("top_k"), "top_k", 1, 10)
    ensure_llm()
    try:
        return 200, rag.answer(question, top_k)
    except rag.NotCalibrated as e:
        raise ApiError(503, "NOT_CALIBRATED", str(e)) from e
    except rag.IndexMismatch as e:
        raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
    except llm_client.LLMError as e:
        raise ApiError(502, "LLM_ERROR", f"LLM 호출 실패: {e}") from e


def handle_rag_quick(data):
    """신경망 의미 캐시(qa_cache) + 백그라운드 요약 저장 기반 빠른 RAG 답변."""
    data = json_object(data)
    question = req_str(data, "question", 2, 500)
    top_k = req_int(data.get("top_k"), "top_k", 1, 10)
    use_cache = data.get("use_cache", True)
    bg = data.get("background_distill", True)
    if not isinstance(use_cache, bool):
        raise bad("use_cache", "use_cache는 true 또는 false여야 합니다")
    if not isinstance(bg, bool):
        raise bad("background_distill", "background_distill은 true 또는 false여야 합니다")
    ensure_llm()
    try:
        return 200, rag.quick_answer(question, top_k, use_cache=use_cache, background_distill=bg)
    except rag.NotCalibrated as e:
        raise ApiError(503, "NOT_CALIBRATED", str(e)) from e
    except rag.IndexMismatch as e:
        raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
    except llm_client.LLMError as e:
        raise ApiError(502, "LLM_ERROR", f"LLM 호출 실패: {e}") from e


def handle_rag_cache(args=None):
    limit = req_int((args or {}).get("limit"), "limit", 1, 50) or 12
    return 200, {"items": database.recent_qa_cache(limit=limit), "stats": database.qa_cache_stats()}


def handle_delete_rag_cache(cache_id):
    deleted = database.delete_qa_cache(cache_id)
    if not deleted:
        raise ApiError(404, "NOT_FOUND", f"{cache_id}번 빠른 답변 캐시가 없습니다")
    return 200, {"ok": True, "deleted_cache_id": cache_id}


def handle_board_summarize(data):
    data = json_object(data)
    q = req_str(data, "q", 1, 100, required=False)
    tag = req_str(data, "tag", 1, 20, required=False)
    days = req_int(data.get("days"), "days", 1, 365)
    ensure_llm()
    try:
        return 200, rag.summarize_board_list(q=q, tag=tag, days=days)
    except rag.IndexMismatch as e:
        raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
    except llm_client.LLMError as e:
        raise ApiError(502, "LLM_ERROR", f"목록 요약 실패: {e}") from e


def handle_agent_run(data):
    data = json_object(data)
    query = req_str(data, "query", 2, 500, required=False)
    mode = data.get("mode") or None
    if not query and not mode:
        raise bad("query", "query와 mode 중 하나는 있어야 합니다")
    if mode is not None and (not isinstance(mode, str) or mode not in agent.MODES):
        raise bad("mode", f"mode는 {', '.join(agent.MODES)} 중 하나여야 합니다")
    post_id = req_int(data.get("post_id"), "post_id", 1, 10**9)
    draft = data.get("draft")
    if draft is not None:
        if not isinstance(draft, dict):
            raise bad("draft", "draft는 {title, body} 객체여야 합니다")
        draft = {"title": req_str(draft, "title", 0, 100, required=False) or "",
                 "body": req_str(draft, "body", 0, 5000, required=False) or ""}
    ensure_llm()
    return 200, agent.run_agent(query, mode=mode, post_id=post_id, draft=draft)


# ---------- 고도화 API: 유사글 추천, 통계/인덱스 상태, 로그 모니터, MCP 워크벤치 ----------
def handle_related_posts(post_id, args=None):
    if database.get_post(post_id) is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    limit = req_int((args or {}).get("limit"), "limit", 1, 10) or config.RELATED_POSTS_LIMIT
    try:
        related = rag.related_posts(post_id, top_k=limit)
    except rag.IndexMismatch as e:
        raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
    return 200, {"post_id": post_id, "related": related, "llm_calls": 0}


def handle_stats(args=None):
    days = req_int((args or {}).get("days"), "days", 1, 365) or 7
    stats = database.board_stats(days=days)
    routing = llm_client.routing_info()
    return 200, {
        **stats,
        "tags": database.all_tag_counts(),
        "llm_configured": routing["configured"],
        "chat_model": config.CHAT_MODEL or None,
        "embed_model": config.EMBED_MODEL or None,
        "routing": routing,
        "qa_cache": database.qa_cache_stats(),
        "thresholds": {
            "evidence": config.EVIDENCE_THRESHOLD,
            "dup_high": config.DUP_HIGH,
            "dup_medium": config.DUP_MEDIUM,
        },
        "mcp_tools": [t["name"] for t in mcp_tools.mcp_catalog()],
    }


def handle_logs(args=None):
    args = args or {}
    agent_limit = req_int(args.get("agent_limit"), "agent_limit", 1, 50) or 15
    tool_limit = req_int(args.get("tool_limit"), "tool_limit", 1, 100) or 30
    agents = []
    for row in database.recent_agent_logs(limit=agent_limit):
        resp = {}
        try:
            resp = json.loads(row["response_json"])
        except ValueError:
            pass
        agents.append({
            "id": row["id"],
            "trace_id": row["trace_id"],
            "user_request": row["user_request"],
            "request_type": row["request_type"],
            "used_tools": json.loads(row["used_tools_json"]),
            "steps": json.loads(row["steps_json"]),
            "stop_reason": row["stop_reason"],
            "llm_calls": resp.get("llm_calls"),
            "duration_ms": resp.get("duration_ms"),
            "failures": resp.get("failures", []),
            "warnings": resp.get("warnings", []),
            "created_at": row["created_at"],
        })
    return 200, {"agent_logs": agents, "tool_logs": database.recent_tool_logs(limit=tool_limit)}


def handle_mcp_tools():
    return 200, {"tools": mcp_tools.mcp_catalog()}


def handle_mcp_call(data):
    data = json_object(data)
    tool = req_str(data, "tool", 1, 60)
    arguments = data.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise bad("arguments", "arguments는 JSON 객체여야 합니다")
    spec = mcp_tools.TOOL_SPECS.get(tool)
    if spec is not None and not spec.get("mcp"):
        # Agent 전용 비공개 tool(예: rag_search)은 MCP 워크벤치에서 차단하고 로그에 남긴다
        blocked = mcp_tools.error("TOOL_NOT_ALLOWED", f"MCP로 공개되지 않은 내부 tool입니다: {tool}")
        mcp_tools.log_call("workbench", tool, arguments, blocked, 0)
        return 200, blocked
    return 200, mcp_tools.run_tool(tool, arguments, trace_id="workbench")


def handle_rag_reindex():
    ensure_llm()
    try:
        res = rag.reindex_all()
    except llm_client.LLMError as e:
        raise ApiError(502, "LLM_ERROR", f"재인덱싱 실패: {e}") from e
    rag.prewarm_all_posts_qa()
    return 200, res


# ---------- Flask 연결 ----------
def create_app():
    from flask import Flask, jsonify, render_template, request

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    database.init_schema()
    try:
        rag.check_index(at_startup=llm_client.is_configured())
    except Exception:
        log.exception("시작 때 인덱스 검사 실패 (서버는 계속 뜬다)")

    def respond(fn, *args):
        try:
            status, body = fn(*args)
        except ApiError as e:
            status, body = e.status, e.body()
        return jsonify(body), status

    @app.get("/favicon.ico")
    def favicon():
        return app.send_static_file("favicon.ico")

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/posts/new")
    def post_new():
        return render_template("post_new.html")

    @app.get("/posts/<int:post_id>")
    def post_detail(post_id):
        return render_template("post_detail.html", post_id=post_id)

    @app.get("/assistant")
    def assistant():
        return render_template("assistant.html")

    @app.get("/monitor")
    def monitor():
        return render_template("monitor.html")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'",
        )
        return response

    def req_ip():
        # 기본값은 직접 연결 소켓 IP(remote_addr)만 신뢰해 X-Forwarded-For 헤더 위조를 막는다.
        if config.TRUST_PROXY:
            fwd = request.headers.get("X-Forwarded-For")
            if fwd:
                return fwd
        return request.remote_addr or ""

    @app.get("/api/posts")
    def api_list_posts():
        return respond(handle_list_posts, request.args)

    @app.get("/api/posts/<int:post_id>")
    def api_get_post(post_id):
        return respond(handle_get_post, post_id, req_ip())

    @app.get("/api/posts/<int:post_id>/related")
    def api_related_posts(post_id):
        return respond(handle_related_posts, post_id, request.args)

    @app.post("/api/posts")
    def api_create_post():
        return respond(handle_create_post, request.get_json(silent=True), req_ip())

    @app.delete("/api/posts/<int:post_id>")
    def api_delete_post(post_id):
        return respond(handle_delete_post, post_id, req_ip())

    @app.post("/api/posts/<int:post_id>/comments")
    def api_add_comment(post_id):
        return respond(handle_add_comment, post_id, request.get_json(silent=True), req_ip())

    @app.delete("/api/posts/<int:post_id>/comments/<int:comment_id>")
    def api_delete_comment(post_id, comment_id):
        return respond(handle_delete_comment, post_id, comment_id, req_ip())

    @app.post("/api/rag/ask")
    def api_rag_ask():
        return respond(handle_rag_ask, request.get_json(silent=True))

    @app.post("/api/rag/quick")
    def api_rag_quick():
        return respond(handle_rag_quick, request.get_json(silent=True))

    @app.get("/api/rag/cache")
    def api_rag_cache():
        return respond(handle_rag_cache, request.args)

    @app.delete("/api/rag/cache/<int:cache_id>")
    def api_delete_rag_cache(cache_id):
        return respond(handle_delete_rag_cache, cache_id)

    @app.post("/api/board/summarize")
    def api_board_summarize():
        payload = request.get_json(silent=True) if request.data else {}
        return respond(handle_board_summarize, payload)

    @app.post("/api/rag/reindex")
    def api_rag_reindex():
        return respond(handle_rag_reindex)

    @app.post("/api/agent/run")
    def api_agent_run():
        return respond(handle_agent_run, request.get_json(silent=True))

    @app.get("/api/stats")
    def api_stats():
        return respond(handle_stats, request.args)

    @app.get("/api/logs")
    def api_logs():
        return respond(handle_logs, request.args)

    @app.get("/api/mcp/tools")
    def api_mcp_tools():
        return respond(handle_mcp_tools)

    @app.post("/api/mcp/call")
    def api_mcp_call():
        return respond(handle_mcp_call, request.get_json(silent=True))

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(ApiError(413, "PAYLOAD_TOO_LARGE", f"요청 본문은 {config.MAX_CONTENT_LENGTH // 1024}KB 이하여야 합니다").body()), 413

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify(ApiError(404, "NOT_FOUND", "없는 API 경로입니다").body()), 404
        return e

    @app.errorhandler(500)
    def internal(_e):
        return jsonify(ApiError(500, "INTERNAL_ERROR", "서버 내부 오류입니다").body()), 500

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    create_app().run(debug=False)
