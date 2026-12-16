"""게시판 기능을 tool로 정리. 모든 호출은 call_tool()을 거쳐 입력 검증 -> 실행 -> 로그 저장된다.

응답 형식:  성공 {"ok": true, "result": ...}
           실패 {"ok": false, "error": {"code": "...", "message": "..."}}
"""
import re
import sys
import time
from collections import Counter
from datetime import date

import db
import llm
import rag


class ToolError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


# ---------- 입력 검증 ----------
TYPES = {"string": str, "integer": int}


def validate(schema, args):
    if not isinstance(args, dict):
        raise ToolError("INVALID_INPUT", "입력은 JSON 객체여야 합니다")
    props = schema["properties"]
    for key in args:
        if key not in props:
            raise ToolError("INVALID_INPUT", f"알 수 없는 필드: {key}")
    for key in schema.get("required", []):
        if args.get(key) in (None, ""):
            raise ToolError("INVALID_INPUT", f"필수 필드 누락: {key}")
    for key, val in args.items():
        spec = props[key]
        if val is None:
            continue
        typ = TYPES[spec["type"]]
        if not isinstance(val, typ) or (typ is int and isinstance(val, bool)):
            raise ToolError("INVALID_INPUT", f"{key}는 {spec['type']} 타입이어야 합니다")
        if "minimum" in spec and val < spec["minimum"] or "maximum" in spec and val > spec["maximum"]:
            raise ToolError("INVALID_INPUT", f"{key}는 {spec.get('minimum')}~{spec.get('maximum')} 범위여야 합니다")
        if spec.get("format") == "date":
            try:  # 문자열로 비교하므로 20261207 같은 다른 ISO 표기도 막는다
                if date.fromisoformat(val).isoformat() != val:
                    raise ValueError
            except ValueError:
                raise ToolError("INVALID_INPUT", f"{key}는 YYYY-MM-DD 형식이어야 합니다")
        if spec["type"] == "string" and len(val) > spec["maxLength"]:
            raise ToolError("INVALID_INPUT", f"{key}가 너무 깁니다")


def _post_or_404(post_id):
    p = db.get_post(post_id)
    if not p or p["hidden"]:  # 숨긴 글은 AI에게 없는 글이다
        raise ToolError("NOT_FOUND", f"게시글 #{post_id}이(가) 없습니다")
    return p


def _brief(p, score=None):
    out = {"id": p["id"], "title": p["title"], "author": p["author"], "tags": p["tags"],
           "created_at": p["created_at"]}
    if "comment_count" in p:
        out["comment_count"] = p["comment_count"]
    if score is not None:
        out["score"] = score
    return out


# ---------- tools ----------
def search_posts(query=None, tag=None, date_from=None, date_to=None, limit=5):
    """키워드(유사도), 태그, 기간으로 게시글 검색. 태그와 기간은 검색어가 있든 없든 db.find_posts(SQL) 한 곳에서 거른다."""
    if query:
        hits = [h for h in rag.search_posts(query, k=None, level="min") if rag.reaches(h)]  # k=None: 기준을 넘는 글 전부
        posts = {p["id"]: p for p in db.find_posts(tag, date_from, date_to, ids=[h["post_id"] for h in hits])}
        # 1등 기준 자르기는 태그·기간·숨김을 거른 뒤에: 먼저 자르면 조건에 안 맞는 글의 높은 점수에 맞는 글이 잘린다
        hits = rag.relevant([h for h in hits if h["post_id"] in posts])
        # snippet: 질문과 가장 가까운 조각 (앞줄 "[#id] 제목"은 빼고). 이것만으로 답할 수 있으면 get_post를 또 부르지 않는다
        # complete: 글과 댓글이 조각 하나에 다 들어가서 snippet이 곧 글 전체다
        result = [{**_brief(posts[h["post_id"]], h["score"]), "snippet": h["chunk"].split("\n", 1)[-1],
                   "complete": len(h["chunks"]) == 1} for h in hits]
    else:
        result = [_brief(p) for p in db.find_posts(tag, date_from, date_to)]  # 기간과 태그는 SQL에서 거른다
    return {"count": len(result), "posts": result[:limit],
            "tag_counts": dict(Counter(t for r in result for t in r["tags"]).most_common(10))}


def get_post(post_id):
    """게시글 ID로 본문과 댓글 조회."""
    return _post_or_404(post_id)


SUMMARY_SYSTEM = """게시글과 댓글 스레드를 한국어로 요약한다. 글과 댓글에 적힌 내용만 쓰고, 적혀 있지 않은 내용은 추가하지 않는다. 형식:
- 질문 요지: 한 문장
- 댓글 흐름: 댓글 순서대로 핵심 의견 2~4줄 (작성자 표시)
- 결론/남은 쟁점: 한 문장
- 분위기: 평온 / 의견 대립 / 공격적 표현 있음 중 하나와 근거"""


def summarize_thread(post_id):
    """게시글과 댓글 흐름 요약 (LLM). LLM 실패 시 추출 요약으로 대체."""
    p = _post_or_404(post_id)
    thread = rag.post_to_document(p)
    try:
        return {"post_id": p["id"], "title": p["title"], "summary": llm.ask(SUMMARY_SYSTEM, thread, 800),
                "mode": "llm"}
    except llm.LLMError as e:
        lines = [f"- 질문 요지: {p['body'][:80]}…"] + [f"- {c['author']}: {c['body'][:60]}" for c in p["comments"]]
        return {"post_id": p["id"], "title": p["title"], "summary": "\n".join(lines),
                "mode": "fallback", "llm_error": str(e)[:120]}


def suggest_tags(title, body=""):
    """유사 게시글의 태그 + 본문에 등장하는 기존 태그로 추천 (LLM 없이 동작)."""
    text = f"{title}\n{body}"
    score = Counter()
    for h in rag.search_posts(text, k=5, level="min"):
        if not rag.reaches(h):
            continue
        for t in db.get_post(h["post_id"])["tags"]:
            score[t] += h["score"]
    all_tags = db.visible_tags()
    lowered = text.lower()
    for t in all_tags:
        if re.search(rf"(?<![a-z0-9]){re.escape(t.lower())}(?![a-z0-9])", lowered):  # "UDP"에 "DP"가 걸리지 않게
            score[t] += 0.5
    return {"tags": [t for t, _ in score.most_common(5)]}


def detect_duplicate(title, body=""):
    """새 글과 유사한 기존 글 탐지. 판정 기준 점수는 rag.LIMITS."""
    hits = [h for h in rag.search_posts(f"{title}\n{body}", k=5, level="min") if rag.reaches(h, "possible")]  # min: 상위 5개를 고르는 범위를 전과 같게
    similar = [{"id": h["post_id"], "title": h["title"], "score": h["score"]} for h in hits]
    # any: 순서에 TF-IDF가 섞여 있어 점수가 가장 높은 글이 1등이 아닐 수 있다
    level = "high" if any(rag.reaches(h, "high") for h in hits) else "possible" if hits else "low"
    return {"duplicate_level": level, "similar_posts": similar}


def _s(desc, **kw):
    return {"type": "string", "description": desc, "maxLength": 5000, **kw}


TOOLS = {
    "search_posts": (search_posts, "키워드(의미 유사도), 태그, 기간(YYYY-MM-DD)으로 게시글을 검색한다. "
                     "query가 있으면 글마다 질문과 가장 가까운 본문 조각(snippet)도 준다. complete가 true면 snippet이 글과 댓글 전체이므로 get_post를 부르지 않는다. "
                     "complete가 false이고 snippet으로 부족할 때만 get_post로 전체를 읽는다. "
                     "query 없이 기간만 주면 그 기간의 글 목록과 태그 빈도(tag_counts)를 돌려준다.", {
        "type": "object", "properties": {
            "query": _s("검색어", maxLength=500), "tag": _s("태그 이름"),
            "date_from": _s("시작일 YYYY-MM-DD", format="date"), "date_to": _s("종료일 YYYY-MM-DD", format="date"),
            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "최대 개수 (기본 5)"}},
        "required": []}),
    "get_post": (get_post, "게시글 ID로 본문, 태그, 댓글 전체를 조회한다.", {
        "type": "object", "properties": {"post_id": {"type": "integer", "minimum": 1, "description": "게시글 번호"}}, "required": ["post_id"]}),
    "summarize_thread": (summarize_thread, "게시글과 댓글 흐름을 요약하고 분위기(논쟁 여부)를 판단한다. "
                         "글 전체를 그대로 읽으려면 get_post를 쓴다.", {
        "type": "object", "properties": {"post_id": {"type": "integer", "minimum": 1, "description": "게시글 번호"}}, "required": ["post_id"]}),
    "suggest_tags": (suggest_tags, "제목과 본문을 보고 기존 게시판 태그 중에서 추천한다.", {
        "type": "object", "properties": {"title": _s("제목", maxLength=200), "body": _s("본문")},
        "required": ["title"]}),
    "detect_duplicate": (detect_duplicate, "새 글 초안과 유사한 기존 게시글을 찾아 중복 가능성(high/possible/low)을 판단한다. "
                         "similar_posts의 id를 get_post로 읽으면 이미 답이 있는지 확인할 수 있다.", {
        "type": "object", "properties": {"title": _s("제목 또는 질문", maxLength=500), "body": _s("본문")},
        "required": ["title"]}),
}


def call_tool(name, args):
    start = time.perf_counter()
    try:
        if name not in TOOLS:
            raise ToolError("UNKNOWN_TOOL", f"없는 tool: {name}")
        fn, _, schema = TOOLS[name]
        validate(schema, args)
        out = {"ok": True, "result": fn(**args)}
    except ToolError as e:
        out = {"ok": False, "error": {"code": e.code, "message": e.message}}
    except Exception as e:  # tool 내부 버그도 Agent가 실패 이유를 알 수 있게 돌려준다
        out = {"ok": False, "error": {"code": "INTERNAL_ERROR", "message": f"{type(e).__name__}: {e}"}}
    ms = int((time.perf_counter() - start) * 1000)
    db.log_tool(name, args, out["ok"], out, ms)
    print(f"[tool] {name} {args} -> {'ok' if out['ok'] else out['error']['code']} ({ms}ms)", file=sys.stderr)  # stdout은 MCP stdio 통신용
    return out


def tool_defs():
    """LLM에 넘길 tool 정의 (이름, 설명, JSON Schema). agent.py가 Gemini 형식으로 감싼다."""
    return [{"name": n, "description": d, "input_schema": s} for n, (_, d, s) in TOOLS.items()]
