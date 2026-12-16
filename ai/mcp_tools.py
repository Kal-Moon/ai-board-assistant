"""tool 8개(MCP 노출 7개 + Agent 전용 rag_search 1개)와 공통 래퍼 run_tool (설계 §9 + 고도화).

Agent는 run_tool을 직접 부르고(경로 a), MCP 서버도 같은 run_tool을 부른다(경로 b).
두 길이 같은 래퍼를 지나므로 검증·오류·로그 규칙이 하나다. 이 모듈은 print하지 않는다 (MCP 서버 안에서 stdout은 JSON-RPC 통로).
"""
# --- 풀이: tool을 부르는 길이 세 갈래다: (a) Agent, (b) MCP 서버(mcp_server.py), (c) 웹 워크벤치(app.py /api/mcp/call).
# --- 세 길 모두 run_tool 하나를 지나므로 입력 검사, 오류 모양, 로그 남기기가 한 가지 규칙으로 통일된다.
# --- print 금지 이유: MCP 서버 안에서는 stdout이 메시지 통로라서 print 한 줄이 통신을 깨뜨린다.
import json
import logging
import re
import time
from collections import Counter

import config
from ai import llm_client, rag
from db import database

log = logging.getLogger(__name__)

# 오류 코드 → tool_logs.status에 적을 값. 여러 코드가 같은 status(validation_error)로 묶인다.
STATUS = {"VALIDATION_ERROR": "validation_error", "UNKNOWN_TOOL": "validation_error", "TOOL_NOT_ALLOWED": "validation_error",
          "NOT_FOUND": "not_found", "EXECUTION_ERROR": "execution_error", "BLOCKED": "blocked_repeat"}

# 운영자 보조(analyze_moderation) 휴리스틱 과열·공격성 신호 패턴
# --- 풀이: '휴리스틱' = LLM 없이 정규식 규칙으로 판단한다는 뜻. 세 묶음 중 어디에 걸렸는지가 '신호'로 기록된다.
MODERATION_SIGNALS = [
    ("공격적 어조", re.compile(r"무책임|민폐|징징|대충|가치도\s*없|안\s*아깝|왜\s*들어오|기본도\s*안")),
    ("감정 격화", re.compile(r"공격적|지나치|몰아가|인신공격|감정이\s*격|핑계|뻔한데")),
    ("강한 부정/단정", re.compile(r"할\s*가치도|말도\s*안|어이없|한심")),
]


# 글이 없을 때 tool 본체가 던지는 예외 → run_tool이 NOT_FOUND로 바꾼다
class NotFound(Exception):
    pass


# 입력이 규칙에 안 맞을 때 validate가 던지는 예외. field = 문제가 된 인자 이름 → run_tool이 VALIDATION_ERROR로 바꾼다
class ToolInputError(Exception):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


# 역할: 실패 응답 모양을 한 가지로 만든다. 예: error("NOT_FOUND", "3번 게시글이 없습니다") → {"ok": False, "error_code": "NOT_FOUND", "message": ...}
def error(code, message, field=None):
    out = {"ok": False, "error_code": code, "message": message}
    if field:
        out["field"] = field
    return out


# ---------- LLM 출력 다루기 ----------
def parse_json_object(text):
    """모델 문장에서 JSON 객체 하나를 꺼낸다. ```json 울타리나 앞뒤 설명문이 붙어도 첫 { 부터 마지막 } 까지 읽는다."""
    # --- 풀이: 모델이 '```json { ... } ```'처럼 설명이나 울타리를 붙여도, 첫 { 부터 마지막 } 까지만 잘라 JSON으로 읽는다. 객체가 아니면 ValueError.
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("LLM 출력에 JSON 객체가 없습니다")
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("LLM 출력이 JSON 객체가 아닙니다")
    return data


# 역할: 빈칸이 아닌 문자열인가? 예: '  ' → False
def _nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


# 아래 check_* 3개 = LLM이 낸 결과가 약속한 모양인지 검사(output_check). 문제가 있으면 그 이유 문장을, 없으면 None을 돌려준다.
def check_summary(data):
    for key in ("core_question", "conclusion"):
        if not _nonempty_str(data.get(key)):
            return f"{key}가 비어 있습니다"
    flow = data.get("flow")
    if not isinstance(flow, list) or not flow or not all(_nonempty_str(x) for x in flow):
        return "flow는 비어 있지 않은 문장 목록이어야 합니다"
    return None


def check_suggest(data):
    titles = data.get("title_candidates")
    if not isinstance(titles, list) or not any(_nonempty_str(t) for t in titles):
        return "제목 후보가 1개 이상이어야 합니다"
    tags = data.get("tags")
    if not isinstance(tags, list) or not 2 <= len(tags) <= 5:
        return f"태그는 2~5개여야 합니다 (받은 개수: {len(tags) if isinstance(tags, list) else '목록 아님'})"
    return None


def check_draft(data):
    if not _nonempty_str(data.get("title")):
        return "title이 비어 있습니다"
    if not _nonempty_str(data.get("body")) or len(data["body"].strip()) < 10:
        return "body는 10자 이상이어야 합니다"
    tags = data.get("tags")
    if not isinstance(tags, list) or not 2 <= len(tags) <= 5 or not all(_nonempty_str(t) for t in tags):
        return "tags는 2~5개의 비어 있지 않은 문자열 목록이어야 합니다"
    checklist = data.get("checklist")
    if not isinstance(checklist, list) or not all(_nonempty_str(x) for x in checklist):
        return "checklist는 문자열 목록이어야 합니다"
    return None


# ---------- tool 본체 ----------
# --- 풀이: tool 본체 8개. 각 함수는 검사가 끝난 인자만 받는다(검사는 run_tool → validate가 먼저 한다).
def search_posts(keyword=None, tag=None, days=None, limit=10):
    # 역할: 조건으로 글 목록을 찾고, 결과 글들에 붙은 태그 개수도 센다. 본문·작성자는 넘기지 않는다(목록용).
    posts = database.list_posts(q=keyword, tag=tag, days=days, limit=limit)
    counts = Counter(t for p in posts for t in p["tags"])
    return {"posts": [{"post_id": p["id"], "title": p["title"], "tags": p["tags"], "created_at": p["created_at"],
                       "comment_count": p["comment_count"]} for p in posts],
            "tag_counts": dict(counts.most_common())}


# 역할: 글 하나 전체(본문, 댓글, 태그). 없으면 NotFound.
def get_post(post_id):
    post = database.get_post(post_id)
    if post is None:
        raise NotFound(f"{post_id}번 게시글이 없습니다")
    return post


def thread_text(post, limit):
    """본문과 댓글을 limit자 안으로 줄인다. 뒤쪽 댓글부터 빼고, 뺀 개수를 적는다."""
    # --- 풀이: LLM에 넣을 글자 수를 limit 안으로 맞춘다. 본문을 먼저 넣고, 댓글은 앞에서부터 들어가는 만큼만 넣은 뒤 빠진 개수를 적어 모델이 '더 있다'는 걸 알게 한다.
    head = f"[제목] {post['title']}\n[본문]\n{post['body']}"[:limit]
    lines = [f"- {c['author']}: {c['body']}" for c in post["comments"]]
    kept = []
    for line in lines:
        if len(head) + len("\n[댓글]\n") + sum(len(x) + 1 for x in kept) + len(line) > limit:
            break
        kept.append(line)
    text = head + "\n[댓글]\n" + ("\n".join(kept) if kept else "(없음)")
    omitted = len(lines) - len(kept)
    return (text + f"\n(뒤쪽 댓글 {omitted}개 생략)") if omitted else text


# 역할: 글과 댓글을 LLM에게 주고 {핵심 질문, 흐름, 결론} JSON을 받는다. 모양 검사는 check_summary가 한다.
def summarize_thread(post_id):
    post = database.get_post(post_id)  # get_post tool을 다시 부르지 않는다: tool 로그가 두 줄 생기고 호출 횟수 계산이 흐려지기 때문
    # --- 풀이: get_post tool을 거치면 tool_logs에 호출이 두 줄 남고 Agent의 'tool당 2회' 세기도 섞인다. 그래서 DB 함수를 직접 부른다.
    if post is None:
        raise NotFound(f"{post_id}번 게시글이 없습니다")
    messages = [
        {"role": "system", "content": "게시글과 댓글의 흐름을 요약한다. JSON 하나만 출력한다: "
                                      '{"core_question": "핵심 질문 한 문장", "flow": ["댓글 흐름을 순서대로 한 줄씩"], '
                                      '"conclusion": "결론 한 문장"}. 댓글이 없으면 flow를 ["댓글 없음"]으로 쓴다. 한국어로 쓴다.'},
        {"role": "user", "content": thread_text(post, config.PROMPT_CHAR_LIMIT)},
    ]
    data = parse_json_object(llm_client.chat(messages)["text"])
    return {"post_id": post["id"], "title": post["title"], "core_question": data.get("core_question"),
            "flow": data.get("flow"), "conclusion": data.get("conclusion")}


# 역할: 초안을 보고 제목 후보와 태그를 추천한다. 기존 태그 목록을 함께 줘서 같은 뜻의 새 태그가 늘어나지 않게 한다.
def suggest_tags(body, title=None):
    existing = database.all_tag_names()
    messages = [
        {"role": "system", "content": "게시글 초안의 제목 후보와 태그를 추천한다. 아래 기존 태그를 우선 쓰고, 꼭 필요할 때만 새 태그를 만든다. "
                                      'JSON 하나만 출력한다: {"title_candidates": ["제목 1~3개"], "tags": ["태그 2~5개"]}. 한국어로 쓴다.\n'
                                      f"[기존 태그] {', '.join(existing)}"},
        {"role": "user", "content": f"[제목] {title or '(없음)'}\n[본문]\n{body}"},
    ]
    data = parse_json_object(llm_client.chat(messages)["text"])
    tags = data.get("tags")
    if isinstance(tags, list):
        tags = [str(t).strip().lstrip("#").strip() for t in tags]  # 개수는 자르지 않는다: 2~5개 규칙 위반을 output_check가 잡게 하기 위함
    # --- 풀이: 여기서 5개로 잘라 버리면 모델이 6개를 내도 통과한다. 자르지 않고 그대로 두어 check_suggest가 '2~5개 규칙 위반'으로 잡게 한다.
    known = {t.lower() for t in existing}
    return {"title_candidates": data.get("title_candidates"), "tags": tags,
            "new_tags": [t for t in tags if t.lower() not in known] if isinstance(tags, list) else []}
            # new_tags: 기존 목록에 없는 태그만 따로 알려 준다


# 역할: 초안과 비슷한 기존 글을 RAG 검색으로 찾고, 가장 높은 점수로 중복 정도를 매긴다.
# 예: 최고 점수 0.81 → high(DUP_HIGH 0.78 이상), 0.72 → medium(0.70 이상), 0.60 → low
def detect_duplicate(body, title=None, top_k=3):
    query = f"{title}\n{body}" if title else body
    results = rag.search(query, top_k)
    best = max((r["score"] for r in results), default=0.0)
    level = ("high" if best >= rag.threshold("DUP_HIGH")
             else "medium" if best >= rag.threshold("DUP_MEDIUM") else "low")
    return {"level": level, "best_score": round(best, 4),
            "related": [{"post_id": r["post_id"], "title": r["title"], "score": r["score"]} for r in results]}


def create_post_draft(topic, details=None, style="question"):
    """과제 명세 MCP tool #6: 주제와 메모를 받아 제목, 구조화된 본문, 태그, 체크리스트 초안을 생성한다."""
    # --- 풀이: 과제 명세에 있는 MCP tool 6개 중 6번째. style에 따라 본문 틀(질문글/토론글/회고글)을 다르게 준다.
    existing = database.all_tag_names()
    style_guide = {
        "question": "학습 질문글 형식 ([배경/상황], [시도해 본 것], [구체적인 질문])",
        "discussion": "토론글 형식 ([논의 주제], [현재 쟁점], [의견을 듣고 싶은 부분])",
        "retrospective": "회고글 형식 ([진행 내용], [잘된 점], [아쉬운 점 및 개선 계획])",
    }.get(style, f"{style} 형식")
    # 목록에 없는 style이면 그 이름을 그대로 '○○ 형식'으로 넘긴다
    messages = [
        {"role": "system", "content": (
            "너는 개발자 학습 게시판 글쓰기 코치다. 사용자의 메모를 바탕으로 명확하고 읽기 좋은 게시글 초안을 만든다.\n"
            f"형식: {style_guide}\n"
            "아래 기존 태그를 우선 사용해 2~5개 고른다.\n"
            'JSON 하나만 출력한다: {"title": "제목", "body": "구조화된 본문", "tags": ["태그1", "태그2"], '
            '"checklist": ["게시 전 확인 항목 2~3개"]}. 한국어로 쓴다.\n'
            f"[기존 태그] {', '.join(existing)}"
        )},
        {"role": "user", "content": f"[주제] {topic}\n[추가 메모]\n{details or '(없음)'}"},
    ]
    data = parse_json_object(llm_client.chat(messages)["text"])
    tags = data.get("tags")
    if isinstance(tags, list):
        tags = [str(t).strip().lstrip("#").strip() for t in tags if str(t).strip()]
    return {
        "title": (data.get("title") or "").strip(),
        "body": (data.get("body") or "").strip(),
        "tags": tags,
        "checklist": data.get("checklist") if isinstance(data.get("checklist"), list) else [],
        "style": style,
    }


# 역할: 글 하나의 과열 점수를 매긴다(LLM 없음).
# heat_score = (걸린 신호 수 × 2) + (번갈아 응수한 횟수 × 2). 6 이상이거나 문제 댓글 3개 이상 → high, 2 이상이거나 1개 이상 → medium
def _score_thread_heat(post):
    flagged_comments = []
    signal_counts = Counter()
    authors = [c["author"] for c in post["comments"]]
    # 같은 두 참여자가 번갈아 3회 이상 응수하면 설전 가중치 부여
    # --- 풀이: 댓글 작성자 순서가 A, B, A처럼 두 칸 전과 같고 바로 앞과 다르면 '번갈아 응수' 1회로 센다. 예: [A, B, A, B] → 2회
    back_and_forth = 0
    for i in range(2, len(authors)):
        if authors[i] == authors[i - 2] and authors[i] != authors[i - 1]:
            back_and_forth += 1

    for c in post["comments"]:
        matched = []
        for label, pat in MODERATION_SIGNALS:
            hits = pat.findall(c["body"])
            if hits:
                matched.append(f"{label}({', '.join(dict.fromkeys(hits))})")
                # dict.fromkeys: 같은 표현이 여러 번 걸려도 이름은 한 번만 적는다
                signal_counts[label] += len(hits)
        if matched:
            flagged_comments.append({
                "author": c["author"],
                "body": c["body"],
                "created_at": c["created_at"],
                "signals": matched,
            })

    heat_score = sum(signal_counts.values()) * 2 + back_and_forth * 2
    if heat_score >= 6 or len(flagged_comments) >= 3:
        severity = "high"
    elif heat_score >= 2 or len(flagged_comments) >= 1:
        severity = "medium"
    else:
        severity = "low"

    return {
        "post_id": post["id"],
        "title": post["title"],
        "created_at": post["created_at"],
        "comment_count": len(post["comments"]),
        "severity": severity,
        "heat_score": heat_score,
        "back_and_forth_turns": back_and_forth,
        "signal_summary": dict(signal_counts),
        "flagged_comments": flagged_comments,
    }


def analyze_moderation(days=14, post_id=None, min_comments=2):
    """운영자 보조 MCP tool: 최근 댓글이 활발한 글(또는 특정 글)에서 논쟁/감정 과열 신호를 탐지한다."""
    # --- 풀이: post_id를 주면 그 글 하나만, 안 주면 최근 days일 안에 댓글이 min_comments개 이상인 글 최대 20개를 검사한다. 걸린 글만 점수 높은 순으로 돌려준다.
    if post_id is not None:
        post = database.get_post(post_id)
        if post is None:
            raise NotFound(f"{post_id}번 게시글이 없습니다")
        posts = [post]
    else:
        posts = database.posts_with_comments(days=days, min_comments=min_comments, limit=20)

    analyzed = [_score_thread_heat(p) for p in posts]
    flagged = [a for a in analyzed if a["severity"] in ("high", "medium")]
    flagged.sort(key=lambda x: (-x["heat_score"], -x["comment_count"], x["post_id"]))
    return {
        "scanned_posts": len(posts),
        "flagged_count": len(flagged),
        "clean_count": len(posts) - len(flagged),
        "flagged_threads": flagged,
    }


# 역할: Agent 전용 RAG 검색. 결과와 함께 '근거가 충분한가(sufficient_evidence)'를 알려 준다. MCP에는 내놓지 않는다(아래 mcp: False).
def rag_search(query, top_k=5):
    results = rag.search(query, top_k)
    return {"results": [{"post_id": r["post_id"], "title": r["title"], "score": r["score"],
                         "lexical_score": r.get("lexical_score", 0.0),
                         "snippet": r["chunks"][0][:config.SNIPPET_CHARS]} for r in results],
            "sufficient_evidence": rag.judge_evidence(results)}


# ---------- 정의 한 곳 (§9.2): 모델용 스키마, MCP 등록, 래퍼 검증이 모두 이 params를 읽는다 ----------
# --- 풀이: tool마다 정보를 이 표 한 곳에만 적는다. 이 표에서 세 가지가 자동으로 만들어진다:
# --- 모델에게 줄 JSON Schema(to_json_schema), MCP 서버 등록과 설명(mcp_server.py), 입력 검사(validate).
# --- 칸 뜻: params = 인자 규칙, handler = 실제 함수, uses_llm = LLM을 부르는가, output_check = 결과 모양 검사, mcp = MCP로 내놓는가
# 여러 tool이 같이 쓰는 '글 번호' 인자 규칙: 필수, 1 이상 정수
POST_ID = {"type": "integer", "required": True, "min": 1, "desc": "게시글 번호"}
TOOL_SPECS = {
    "search_posts": {
        "description": "키워드, 태그, 최근 N일 조건으로 게시글을 찾고 결과 글들의 태그 개수를 센다. 조건이 없으면 최신 글을 돌려준다.",
        "params": {"keyword": {"type": "string", "min_len": 1, "max_len": 50, "desc": "제목·본문에서 찾을 말"},
                   "tag": {"type": "string", "min_len": 1, "max_len": 20, "desc": "태그 이름"},
                   "days": {"type": "integer", "min": 1, "max": 365, "desc": "최근 며칠"},
                   "limit": {"type": "integer", "min": 1, "max": 20, "default": 10, "desc": "최대 개수"}},
        "handler": search_posts, "uses_llm": False, "mcp": True},
    "get_post": {
        "description": "게시글 하나의 본문과 댓글 전부를 가져온다.",
        "params": {"post_id": POST_ID},
        "handler": get_post, "uses_llm": False, "mcp": True},
    "summarize_thread": {
        "description": "게시글과 댓글 흐름을 핵심 질문, 흐름, 결론 세 항목으로 요약한다.",
        "params": {"post_id": POST_ID},
        "handler": summarize_thread, "uses_llm": True, "output_check": check_summary, "mcp": True},
    "suggest_tags": {
        "description": "제목(없어도 됨)과 본문을 보고 제목 후보와 태그 2~5개를 추천한다.",
        "params": {"title": {"type": "string", "min_len": 0, "max_len": 100, "desc": "초안 제목"},
                   "body": {"type": "string", "required": True, "min_len": 5, "max_len": 5000, "desc": "초안 본문"}},
        "handler": suggest_tags, "uses_llm": True, "output_check": check_suggest, "mcp": True},
    "detect_duplicate": {
        "description": "새 글 초안과 비슷한 기존 글을 찾고 중복 가능성을 high, medium, low로 판정한다.",
        "params": {"title": {"type": "string", "min_len": 0, "max_len": 100, "desc": "초안 제목"},
                   "body": {"type": "string", "required": True, "min_len": 5, "max_len": 5000, "desc": "초안 본문"},
                   "top_k": {"type": "integer", "min": 1, "max": 5, "default": 3, "desc": "찾을 개수"}},
        "handler": detect_duplicate, "uses_llm": False, "mcp": True},
    "create_post_draft": {
        "description": "주제와 간단한 메모를 바탕으로 제목, 구조화된 본문, 태그(2~5개), 체크리스트 초안을 생성한다.",
        "params": {"topic": {"type": "string", "required": True, "min_len": 2, "max_len": 200, "desc": "작성하고 싶은 글 주제"},
                   "details": {"type": "string", "min_len": 0, "max_len": 2000, "desc": "배경이나 추가로 담고 싶은 메모"},
                   "style": {"type": "string", "min_len": 1, "max_len": 30, "default": "question",
                             "desc": "글 형식 (question, discussion, retrospective)"}},
        "handler": create_post_draft, "uses_llm": True, "output_check": check_draft, "mcp": True},
    "analyze_moderation": {
        "description": "최근 게시글 또는 지정 게시글의 댓글을 스캔해 논쟁·감정 과열·공격적 어조 신호가 있는 스레드를 탐지한다.",
        "params": {"days": {"type": "integer", "min": 1, "max": 365, "default": 14, "desc": "스캔할 최근 기간(일)"},
                   "post_id": {"type": "integer", "min": 1, "desc": "특정 게시글만 점검할 때의 번호"},
                   "min_comments": {"type": "integer", "min": 1, "max": 50, "default": 2, "desc": "최소 댓글 수"}},
        "handler": analyze_moderation, "uses_llm": False, "mcp": True},
    "rag_search": {
        "description": "질문과 가까운 게시글을 하이브리드 의미 검색으로 찾고, 답의 근거로 충분한지 함께 알려 준다.",
        "params": {"query": {"type": "string", "required": True, "min_len": 2, "max_len": 500, "desc": "질문"},
                   "top_k": {"type": "integer", "min": 1, "max": 10, "default": 5, "desc": "찾을 chunk 개수"}},
        "handler": rag_search, "uses_llm": False, "mcp": False},  # Agent 전용
}


# 역할: params 규칙을 모델·MCP가 읽는 JSON Schema 모양으로 바꾼다. 예: {"type": "integer", "min": 1} → {"type": "integer", "minimum": 1}
def to_json_schema(spec):
    props, required = {}, []
    for name, p in spec["params"].items():
        s = {"type": p["type"], "description": p["desc"]}
        if p["type"] == "integer":
            s["minimum"] = p["min"]
            if "max" in p:
                s["maximum"] = p["max"]
        else:
            s["minLength"], s["maxLength"] = p["min_len"], p["max_len"]
        if "default" in p:
            s["default"] = p["default"]
        props[name] = s
        if p.get("required"):
            required.append(name)
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}
    # additionalProperties: False = 정의에 없는 인자 이름은 받지 않는다고 모델에게 알린다


# 역할: tool 이름 목록 → LLM 호출 때 넘길 tool 설명 목록
def tool_list(names):
    """llm_client.chat에 넘길 공통 모양 목록."""
    return [{"name": n, "description": TOOL_SPECS[n]["description"], "parameters": to_json_schema(TOOL_SPECS[n])} for n in names]


def mcp_catalog():
    """웹 MCP 워크벤치 및 문서용 메타데이터 목록."""
    # --- 풀이: 웹 모니터의 워크벤치 화면이 'MCP로 내놓은 tool' 목록과 입력 모양을 그리는 데 쓴다.
    out = []
    for name, spec in TOOL_SPECS.items():
        if not spec["mcp"]:
            continue
        out.append({
            "name": name,
            "description": spec["description"],
            "uses_llm": spec["uses_llm"],
            "schema": to_json_schema(spec),
        })
    return out


# 역할: 모델이나 사용자가 보낸 인자를 규칙대로 검사하고, 기본값을 채우고, 문자열 앞뒤 공백을 지운 '깨끗한 인자'를 돌려준다.
# 검사 순서: 객체인가 → JSON으로 읽혔는가 → 모르는 인자 이름 → 필수 누락 → 타입·범위·길이
def validate(spec, args):
    """예: get_post {"post_id": 0} → ToolInputError("post_id", "post_id는 1 이상의 정수여야 합니다")"""
    if not isinstance(args, dict):
        raise ToolInputError(None, "인자는 JSON 객체여야 합니다")
    # _raw: 모델이 낸 인자가 JSON으로 안 읽혀 llm_client가 원문을 담아 둔 경우(이번에 llm_client 쪽 처리는 확인하지 않음)
    if "_raw" in args:
        raise ToolInputError("_raw", "인자가 JSON으로 읽히지 않았습니다")
    params = spec["params"]
    for key in args:
        if key not in params:
            raise ToolInputError(key, f"모르는 인자 이름입니다: {key} (쓸 수 있는 이름: {', '.join(params)})")
    clean = {}
    for name, p in params.items():
        value = args.get(name)
        if value is None:
            if p.get("required"):
                raise ToolInputError(name, f"{name}는 필수입니다")
            if "default" in p:
                clean[name] = p["default"]
            continue
        if p["type"] == "integer":
            # bool을 먼저 거른다: True는 정수 1로 통과해 1번 글 조회가 되기 때문 (§9.3 경계)
            # --- 풀이: 파이썬에서 bool은 int의 한 종류라 True가 1로 통과한다. 그러면 '1번 글 조회'가 되므로 bool을 먼저 실패 처리한다.
            bad = isinstance(value, bool) or not isinstance(value, int) or value < p["min"] or value > p.get("max", value)
            # p.get("max", value): 최대값이 없는 규칙이면 value와 비교해 항상 통과
            if bad:
                rng = f"{p['min']} 이상 {p['max']} 이하의" if "max" in p else f"{p['min']} 이상의"
                raise ToolInputError(name, f"{name}는 {rng} 정수여야 합니다")
        else:
            if not isinstance(value, str):
                raise ToolInputError(name, f"{name}는 문자열이어야 합니다")
            value = value.strip()
            if not p["min_len"] <= len(value) <= p["max_len"]:
                raise ToolInputError(name, f"{name}는 {p['min_len']}~{p['max_len']}자여야 합니다 (받은 길이: {len(value)})")
        clean[name] = value
    return clean


# 역할: tool 호출 1번을 tool_logs에 1줄로 남긴다. 인자 500자, 결과 200자로 자른다.
def log_call(trace_id, name, args, result, duration_ms):
    status = "success" if result["ok"] else STATUS.get(result["error_code"], "execution_error")
    try:
        database.insert_tool_log(trace_id, name,
                                 json.dumps(args, ensure_ascii=False, default=str)[:config.LOG_ARG_CHARS],
                                 status, result.get("error_code"),
                                 json.dumps(result, ensure_ascii=False, default=str)[:config.LOG_RESULT_CHARS], duration_ms)
    except Exception:
    # 로그 쓰기가 실패해도(DB 잠김 등) tool 결과는 이미 나왔으므로 돌려주는 쪽을 막지 않는다
        log.exception("tool_logs 쓰기 실패 (tool 결과는 그대로 돌려준다)")


# 역할: 모든 tool 호출이 지나는 문. 순서: 이름 찾기 → validate → 본체 실행 → output_check → 로그.
# 결과는 항상 {"ok": True, "data": ...} 또는 {"ok": False, "error_code": ..., "message": ...} 둘 중 하나다. 예외를 밖으로 던지지 않는다.
def run_tool(name, args, trace_id="standalone"):
    started = time.perf_counter()
    spec = TOOL_SPECS.get(name)
    if spec is None:
        result = error("UNKNOWN_TOOL", f"등록되지 않은 tool입니다: {name}")
    else:
        try:
            data = spec["handler"](**validate(spec, args))
            problem = spec.get("output_check") and spec["output_check"](data)
            # output_check가 없는 tool이면 problem = None(통과)
            # 규칙을 어겨도 LLM을 다시 부르지 않는다: 다시 부르면 tool 하나의 비용 상한이 사라진다
            # --- 풀이: 모델이 규칙을 어겼을 때 다시 부르면 tool 한 번이 LLM 여러 번이 될 수 있다. 비용 상한을 지키려고 한 번만 부르고 실패로 끝낸다.
            result = error("EXECUTION_ERROR", f"LLM 출력 규칙 위반: {problem}") if problem else {"ok": True, "data": data}
        except ToolInputError as e:
            result = error("VALIDATION_ERROR", str(e), e.field)
        except NotFound as e:
            result = error("NOT_FOUND", str(e))
        except Exception as e:
            log.warning("tool %s 실행 오류: %s: %s", name, type(e).__name__, e)
            result = error("EXECUTION_ERROR", f"{type(e).__name__}: {e}")
    log_call(trace_id, name, args, result, int((time.perf_counter() - started) * 1000))
    return result
