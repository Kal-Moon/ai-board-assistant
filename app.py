"""웹 층 (설계 §6 + 고도화 API: 유사글 추천, MCP 워크벤치, 실행 로그 모니터, 의미 검색).

실행: python app.py   (먼저 python -m db.seed && python -m ai.rag --reindex)
요청 처리는 handle_* 일반 함수에 있고, Flask는 create_app() 안에서만 연결한다.
오류 응답 모양은 하나다: {ok: false, error_code, message, field?}
"""
# --- 풀이: 이 파일은 웹 서버 입구다. 구조는 두 층이다.
# --- (1) handle_* 함수: 입력 검사 → DB/RAG/Agent 호출 → (상태 코드, 응답 본문)을 돌려준다. Flask를 몰라서 테스트가 함수를 바로 부를 수 있다.
# --- (2) create_app(): URL과 handle_* 함수를 잇고, ApiError를 JSON 오류 응답으로 바꾼다.
# --- '§6', '고도화'는 이 저장소에 없는 설계 문서를 가리킨다.
import json
import logging
import sys

import config
from ai import agent, llm_client, mcp_tools, rag
from db import database

log = logging.getLogger(__name__)


# API 오류 하나 = HTTP 상태 코드 + 오류 코드 + 메시지 (+ 문제 된 입력 이름). handle_*에서 던지면 respond()가 JSON 응답으로 바꾼다.
class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        super().__init__(message)
        self.status, self.code, self.field = status, code, field

    def body(self):
        out = {"ok": False, "error_code": self.code, "message": str(self)}
        if self.field:
            out["field"] = self.field
        return out


# 역할: 입력 오류(400 VALIDATION_ERROR)를 짧게 만드는 도우미
def bad(field, message):
    return ApiError(400, "VALIDATION_ERROR", message, field)


# ---------- 입력 검증 (신뢰 경계) ----------
# --- 풀이: '신뢰 경계' = 바깥(브라우저)에서 들어온 값을 처음 받는 곳. 여기서 타입·길이를 검사해야 안쪽 코드가 값을 믿고 쓸 수 있다.
# 역할: 문자열 입력 하나를 꺼내 검사한다: 타입, 앞뒤 공백 제거 후 길이 lo~hi.
# required=False면 없거나 빈칸일 때 None. 예: req_str({"title": "  안녕  "}, "title", 2, 100) → "안녕"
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
    # --- 풀이: 주소창 쿼리(?days=7)는 항상 문자열로 오고, JSON 본문은 숫자로 온다. 둘 다 받으려고 숫자 문자열이면 int로 바꾼 뒤 검사한다. 파이썬에서 True는 1로 통과하므로 bool을 따로 거른다.
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.strip().removeprefix("-").isdecimal():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise bad(name, f"{name}는 {lo}~{hi} 사이의 정수여야 합니다")
    return value


# 역할: 요청 본문이 JSON 객체({...})인지 확인. 본문이 없거나 JSON이 깨지면 get_json(silent=True)가 None을 주므로 여기서 400
def json_object(data):
    if not isinstance(data, dict):
        raise bad(None, "JSON 객체 본문이 필요합니다")
    return data


# 역할: LLM 설정이 없으면 503 LLM_NOT_CONFIGURED로 바로 끝낸다 (LLM이 필요한 API 앞에서 부른다)
def ensure_llm():
    try:
        llm_client.require_backend()
    except llm_client.LLMNotConfigured as e:
        raise ApiError(503, "LLM_NOT_CONFIGURED", str(e)) from e


# 역할: IP 문자열을 비교하기 좋은 모양으로 맞춘다. 같은 사람을 같은 IP로 봐야 삭제 권한 비교가 맞는다.
# 예: '::1'(IPv6 내 컴퓨터) → '127.0.0.1', '::ffff:10.0.0.5' → '10.0.0.5', '1.2.3.4, 5.6.7.8' → '1.2.3.4'(첫 번째)
def normalize_ip(raw):
    ip = (raw or "").split(",")[0].strip()
    if ip in ("::1", "::ffff:127.0.0.1"):
        return "127.0.0.1"
    if ip.startswith("::ffff:"):
        return ip[7:]
    return ip


def reindex(post_id):
    # 글은 이미 저장됐으므로 인덱싱이 어떤 이유로 실패해도 201을 준다 (§2.4). 실패는 index_status로 알린다
    # --- 풀이: '§2.4'는 설계 문서 번호. 글 저장은 이미 끝났으니 임베딩 API가 실패해도 글 작성은 성공(201)이다. 대신 응답의 index_status='failed'로 검색에 아직 안 잡힌다는 걸 알린다.
    try:
        return rag.index_post(post_id)
    except Exception:
        log.exception("index_post(%s) 실패", post_id)
        return "failed"


# ---------- 필수 API 6개 (§6.2) ----------
# --- 풀이: 과제가 요구한 API 6개 = 글 목록, 글 상세, 글 작성, 댓글 작성, RAG 질문, Agent 실행 (아래 handle_* 중 해당 함수들).
# 역할: GET /api/posts. 기본은 키워드 검색(LIKE), semantic=1이면 RAG 벡터 검색 순서로 돌려준다.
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
        # 벡터 검색 결과에 목록용 정보(태그, 댓글 수)를 붙이려고, 태그·기간 조건에 맞는 글 최대 200개를 번호로 찾아 둔다
        ranked = []
        for h in hits:
            post = by_id.get(h["post_id"])
            if post:
                ranked.append({**post, "score": h["score"], "lexical_score": h.get("lexical_score", 0.0)})
        return 200, {"posts": ranked[:limit], "mode": "semantic"}
    return 200, {"posts": database.list_posts(q=q, tag=tag, days=days, limit=limit)}


# 역할: GET /api/posts/<번호>. 보는 사람 IP로 삭제 버튼 표시 여부(can_delete)를 함께 준다.
def handle_get_post(post_id, client_ip=None):
    post = database.get_post_with_permissions(post_id, viewer_ip=normalize_ip(client_ip))
    if post is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    return 200, post


# 역할: POST /api/posts. 입력 검사 → 저장 → 인덱싱 → 목록 요약 캐시 지우기 → (성공 시) 빠른 답변 캐시 미리 만들기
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
    # --- 풀이: 새 글이 생기면 '목록 요약'만 낡는다. 다른 질문의 캐시 답은 새 글과 무관하므로 남겨 둔다.
    if idx_status == "ok":
        rag.schedule_post_qa_prewarm(post_id, llm_distill=False)
    # 새 글은 댓글이 없어 LLM 요약할 거리가 적으므로 llm_distill=False (API 호출 0회)
    return 201, {"post": database.get_post_with_permissions(post_id, viewer_ip=ip), "index_status": idx_status}


# 역할: POST /api/posts/<번호>/comments. 댓글이 바뀌면 그 글의 RAG 문서도 바뀌므로 다시 인덱싱한다.
def handle_add_comment(post_id, data, client_ip=""):
    data = json_object(data)
    author = req_str(data, "author", 1, 30)
    body = req_str(data, "body", 1, 2000)
    comment = database.add_comment(post_id, author, body, author_ip=normalize_ip(client_ip))
    if comment is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    idx_status = reindex(post_id)
    database.invalidate_qa_cache_for_post(post_id)  # 이 글과 연관된 캐시만 선택 무효화
    # --- 풀이: 이 글을 근거로 만든 캐시 답만 지운다. 전체 캐시를 비우면 다른 질문의 빠른 답까지 사라지기 때문이다.
    if idx_status == "ok":
        rag.schedule_post_qa_prewarm(post_id, llm_distill=True)
    return 201, {"comment": comment, "index_status": idx_status}


# 역할: DELETE /api/posts/<번호>. 같은 IP일 때만 지운다. 청크·댓글은 DB가 함께 지운다(ON DELETE CASCADE).
def handle_delete_post(post_id, client_ip=""):
    outcome = database.delete_post_by_ip(post_id, normalize_ip(client_ip))
    if outcome == "not_found":
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    if outcome == "forbidden":
        raise ApiError(403, "FORBIDDEN", "같은 IP에서 작성한 게시글만 삭제할 수 있습니다")
    database.invalidate_qa_cache_for_post(post_id)
    return 200, {"ok": True, "deleted_post_id": post_id}


# 역할: DELETE /api/posts/<번호>/comments/<댓글번호>. 지운 뒤 글을 다시 인덱싱한다.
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


# 역할: POST /api/rag/ask. 캐시 없이 RAG 답을 만든다.
# 오류 매핑: 임계값 미측정 → 503, 벡터 모델 불일치 → 503, LLM 실패 → 502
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
    # --- 풀이: AI 도우미 화면이 쓰는 질문 API. 캐시(qa_cache)를 먼저 보고, 없으면 RAG 답을 만든 뒤 캐시에 넣는다. use_cache=false면 캐시를 건너뛴다.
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


# 역할: GET /api/rag/cache. 저장된 빠른 답변 캐시 목록과 통계
def handle_rag_cache(args=None):
    limit = req_int((args or {}).get("limit"), "limit", 1, 50) or 12
    return 200, {"items": database.recent_qa_cache(limit=limit), "stats": database.qa_cache_stats()}


# 역할: DELETE /api/rag/cache/<번호>. 캐시 1건 삭제
def handle_delete_rag_cache(cache_id):
    deleted = database.delete_qa_cache(cache_id)
    if not deleted:
        raise ApiError(404, "NOT_FOUND", f"{cache_id}번 빠른 답변 캐시가 없습니다")
    return 200, {"ok": True, "deleted_cache_id": cache_id}


# 역할: POST /api/board/summarize. 지금 목록 조건(검색어·태그·기간)의 글들을 LLM으로 요약한다.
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


# 역할: POST /api/agent/run. 질문 문장(query) 또는 화면 버튼(mode) 중 하나는 있어야 한다.
# draft(초안 제목·본문)는 길이를 검사해 정리한 뒤 Agent에 넘긴다.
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
# --- 풀이: '고도화 API' = 과제 필수 6개 밖에 덧붙인 API들이다.
# 역할: GET /api/posts/<번호>/related. 저장된 벡터로 비슷한 글을 찾는다(LLM 호출 0회).
def handle_related_posts(post_id, args=None):
    if database.get_post(post_id) is None:
        raise ApiError(404, "NOT_FOUND", f"{post_id}번 게시글이 없습니다")
    limit = req_int((args or {}).get("limit"), "limit", 1, 10) or config.RELATED_POSTS_LIMIT
    try:
        related = rag.related_posts(post_id, top_k=limit)
    except rag.IndexMismatch as e:
        raise ApiError(503, "INDEX_MISMATCH", str(e)) from e
    return 200, {"post_id": post_id, "related": related, "llm_calls": 0}


# 역할: GET /api/stats. 모니터 화면의 숫자들(글·댓글·인덱스 현황, 모델 경로, 캐시 통계, 임계값, MCP tool 목록)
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


# 역할: GET /api/logs. 최근 Agent 로그와 tool 로그. Agent 로그의 JSON 칸을 풀어서 돌려준다.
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
        # response_json이 깨져 있어도 목록 전체가 실패하지 않게 빈 값으로 둔다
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


# 역할: GET /api/mcp/tools. MCP로 내놓은 tool 목록과 입력 모양(워크벤치 화면용)
def handle_mcp_tools():
    return 200, {"tools": mcp_tools.mcp_catalog()}


# 역할: POST /api/mcp/call. 웹 워크벤치에서 tool을 직접 실행한다. MCP 서버와 같은 run_tool을 지나므로 검사·로그 규칙이 같다.
# tool 실패도 HTTP 200으로 주고 본문의 ok:false로 알린다 (통신은 성공, tool이 실패)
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
        # --- 풀이: rag_search는 Agent 안에서만 쓰도록 MCP에 내놓지 않았다. 워크벤치가 이름만 알면 부를 수 있는 구멍을 막고, 막은 사실도 로그에 남긴다.
        blocked = mcp_tools.error("TOOL_NOT_ALLOWED", f"MCP로 공개되지 않은 내부 tool입니다: {tool}")
        mcp_tools.log_call("workbench", tool, arguments, blocked, 0)
        return 200, blocked
    return 200, mcp_tools.run_tool(tool, arguments, trace_id="workbench")


# 역할: POST /api/rag/reindex. 모든 글 벡터를 다시 만들고, 글별 빠른 답변 캐시도 다시 채운다.
def handle_rag_reindex():
    ensure_llm()
    try:
        res = rag.reindex_all()
    except llm_client.LLMError as e:
        raise ApiError(502, "LLM_ERROR", f"재인덱싱 실패: {e}") from e
    rag.prewarm_all_posts_qa()
    return 200, res


# ---------- Flask 연결 ----------
# --- 풀이: Flask는 이 함수 안에서만 import한다. 그래서 Flask가 없어도 위 handle_* 함수는 테스트할 수 있다.
def create_app():
    from flask import Flask, jsonify, render_template, request

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    # 요청 본문이 64KB를 넘으면 Flask가 413으로 거절한다 (아래 too_large가 JSON 오류로 바꾼다)
    database.init_schema()
    # 시작 때 임베딩 모델이 바뀌었으면 전체 재인덱싱. 실패해도 서버는 뜨게 예외를 삼키고 로그만 남긴다.
    try:
        rag.check_index(at_startup=llm_client.is_configured())
    except Exception:
        log.exception("시작 때 인덱스 검사 실패 (서버는 계속 뜬다)")

    # 역할: handle_* 결과 (상태, 본문)를 JSON 응답으로 바꾼다. ApiError면 오류 본문으로 바꾼다. 모든 API가 이것을 지난다.
    def respond(fn, *args):
        try:
            status, body = fn(*args)
        except ApiError as e:
            status, body = e.status, e.body()
        return jsonify(body), status

    # 아래는 화면(HTML) 경로. 화면은 빈 틀만 주고, 데이터는 static/app.js가 /api/*를 불러 채운다.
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

    # 모든 응답에 보안 헤더를 붙인다. setdefault: 이미 있으면 덮어쓰지 않는다.
    # nosniff = 파일 종류 추측 금지, DENY = 다른 사이트가 iframe으로 못 넣음, CSP = 스크립트는 우리 서버 파일만 실행(글 속 <script> 차단)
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
        # --- 풀이: X-Forwarded-For 헤더는 브라우저가 마음대로 적어 보낼 수 있다. 믿으면 남의 IP인 척해서 남의 글을 지울 수 있다.
        # --- 그래서 기본은 실제 접속 IP(remote_addr)만 쓰고, 프록시 뒤에서 TRUST_PROXY를 켰을 때만 헤더를 읽는다(그때 첫 번째 값을 normalize_ip가 고른다).
        if config.TRUST_PROXY:
            fwd = request.headers.get("X-Forwarded-For")
            if fwd:
                return fwd
        return request.remote_addr or ""

    # 아래는 JSON API 경로. 각 경로는 요청에서 값을 꺼내 handle_*에 넘기는 일만 한다. get_json(silent=True)는 JSON이 깨져도 예외 대신 None을 준다.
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
        # 본문 없이 요청해도(전체 목록 요약) 동작하게 빈 객체로 바꾼다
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

    # 아래 세 함수: Flask 기본 HTML 오류 페이지 대신 API 오류 모양(JSON)으로 답한다. 화면 경로(404)는 Flask 기본 응답을 그대로 둔다.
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
    # 로그는 stderr로. debug=False: 오류 화면에 코드가 노출되지 않게 한다.
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    create_app().run(debug=False)
