"""Agent: 요청 분류 -> Gemini가 tool 선택/실행 반복 -> 최종 답변. LLM을 못 쓰면 유형별 고정 계획으로 대체."""
import json
import re
from datetime import date, timedelta

from google.genai import types

import db
import llm
import mcp_tools
import rag

MAX_STEPS = 6          # LLM 호출(반복) 최대 횟수
MAX_SAME_TOOL = 3      # 같은 tool 최대 호출 횟수

INTENTS = {
    "duplicate_check": "중복 글 확인 + 글쓰기 보조 (AI로 점검)",
    "writing_help": "글쓰기 보조 (제목/태그 추천)",
    "thread_summary": "댓글 요약",
    "moderation": "운영자 보조 (논쟁/공격적 댓글 탐지)",
    "weekly_report": "주간 리포트",
    "qa": "게시판 질문 답변",
}

RULES = [  # (intent, 키워드) — 위에서부터 먼저 맞는 것
    ("duplicate_check", ["올려도", "중복", "비슷한 글", "이미 있", "새 글로"]),
    ("moderation", ["논쟁", "싸우", "공격적", "운영자", "신고", "분위기"]),
    ("weekly_report", ["이번 주", "이번주", "주간", "많이 나온", "트렌드", "리포트"]),
    ("thread_summary", ["요약", "정리해", "흐름"]),
    ("writing_help", ["제목", "태그", "추천", "다듬"]),
]


def classify(request, draft=None):
    if draft:
        return "duplicate_check"
    for intent, words in RULES:
        if any(w in request for w in words):
            return intent
    return "qa"


def find_post_id(request):
    # "3번 틀렸다", "C#8"은 글 번호가 아니다
    m = re.search(r"(?<![A-Za-z])#(\d+)|(\d+)번\s*(?:게시)?글", request)
    return int(m.group(1) or m.group(2)) if m else None


SYSTEM = """너는 개발 학습 게시판의 AI 도우미 Agent다. 오늘 날짜: {today}.
사용자 요청 유형(분류 결과): {intent} — {intent_desc}

규칙:
- 답하기 전에 반드시 tool로 게시판 데이터를 확인한다. 추측하지 않는다.
- 같은 tool을 같은 입력으로 다시 부르지 않는다.
- tool이 실패하면 다른 방법을 시도하거나, 실패 사실과 이유를 최종 답변에 적는다.
- 게시글을 언급할 때는 [#id] 제목 형식을 쓴다.
- 최종 답변은 한국어 마크다운으로 간결하게.
{extra}"""

EXTRA = {
    "duplicate_check": """- 순서: detect_duplicate -> 유사도가 높은 글은 get_post로 본문/댓글 확인 -> suggest_tags.
- 최종 답변에 다음 섹션을 모두 포함한다:
  ## 중복 가능성 (높음/있음/낮음 + 이유)
  ## 관련 게시글 (목록)
  ## 제안 (새 글 작성 vs 기존 글에 댓글 — 어느 글에 무엇을 물어볼지)
  ## 개선된 제목
  ## 추천 태그""",
    "weekly_report": "- search_posts에 date_from={week_ago}, date_to={today}, limit=50 을 넣어 이번 주 글과 tag_counts를 본다.",
    "moderation": "- search_posts(limit=50)로 댓글 수(comment_count)가 많은 글을 고르고 summarize_thread로 분위기를 확인한다. 최대 3개.",
    "thread_summary": "- 대상 게시글 ID{post_hint}를 get_post 또는 summarize_thread로 확인한다. ID가 없으면 search_posts로 찾는다.",
}


def _system(intent, post_id):
    today = date.today()
    extra = EXTRA.get(intent, "").format(today=today, week_ago=today - timedelta(days=7),
                                          post_hint=f"(#{post_id})" if post_id else "")
    return SYSTEM.format(today=today, intent=intent, intent_desc=INTENTS[intent], extra=extra)


class Runner:
    """tool 실행 + 반복 방지 + 기록."""

    def __init__(self):
        self.steps, self.seen, self.count, self.failures = [], {}, {}, []
        self.post_ids = set()  # tool 결과로 모델에게 보여 준 글 번호 (답변 출처 검사용)

    def call(self, name, args):
        key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        if key in self.seen:
            out = {"ok": False, "error": {"code": "DUPLICATE_CALL",
                                          "message": "같은 입력으로 이미 호출했습니다. 이전 결과를 사용하세요."}}
        elif self.count.get(name, 0) >= MAX_SAME_TOOL:
            out = {"ok": False, "error": {"code": "TOO_MANY_CALLS", "message": f"{name}은 최대 {MAX_SAME_TOOL}회까지 호출할 수 있습니다."}}
        else:
            out = mcp_tools.call_tool(name, args)
            self.seen[key] = True
            self.count[name] = self.count.get(name, 0) + 1
            if not out["ok"]:
                self.failures.append(f"{name}: {out['error']['message']}")
            else:
                self.post_ids |= _shown_ids(name, out["result"])
        self.steps.append({"type": "tool", "tool": name, "input": args, "ok": out["ok"],
                           "output": out if not out["ok"] else _short(out["result"])})
        return out

    @property
    def tools_used(self):
        return list(dict.fromkeys(s["tool"] for s in self.steps if s["type"] == "tool" and s["ok"]))


def _shown_ids(name, result):
    """tool 결과에 나온 글 번호들. get_post 결과의 댓글 id는 글 번호가 아니라서 tool마다 정해 둔 자리만 본다."""
    if name == "search_posts":
        return {p["id"] for p in result["posts"]}
    if name == "detect_duplicate":
        return {p["id"] for p in result["similar_posts"]}
    if name == "get_post":
        return {result["id"]}
    if name == "summarize_thread":
        return {result["post_id"]}
    return set()


def _short(result):
    s = json.dumps(result, ensure_ascii=False)
    return s if len(s) < 600 else s[:600] + "…"


# ---------- Gemini 함수 호출 루프 ----------
def _plain(v):
    """Gemini가 정수를 16.0처럼 float로 줄 때가 있어 정수로 되돌린다 (tool 입력 검증은 int만 허용)."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _user(text):
    return types.Content(role="user", parts=[types.Part.from_text(text=text)])


def run_llm(request, intent, post_id, r: Runner):
    contents = [_user(request)]
    system = _system(intent, post_id)
    tools = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                       parameters_json_schema=t["input_schema"]) for t in mcp_tools.tool_defs()]
    nudged = False
    for i in range(MAX_STEPS):
        resp = llm.generate(contents, system=system, tools=tools)
        calls = [p.function_call for p in llm.parts_of(resp) if p.function_call]
        if resp.candidates and resp.candidates[0].content:
            contents.append(resp.candidates[0].content)  # 모델 응답을 그대로 (thought signature 보존)
        r.steps.append({"type": "llm", "iteration": i + 1,
                        "finish_reason": str(resp.candidates[0].finish_reason) if resp.candidates else None,
                        "text": llm.text_of(resp)[:300], "tool_calls": [c.name for c in calls]})
        if not calls:
            if not r.tools_used and not nudged:  # tool 없이 끝내려 하면 한 번 되돌린다
                nudged = True
                contents.append(_user("먼저 tool로 게시판 데이터를 확인한 뒤 답하세요."))
                continue
            return llm.text_of(resp)
        results = []
        for c in calls:
            out = r.call(c.name, _plain(dict(c.args or {})))
            results.append(types.Part.from_function_response(name=c.name, response=out, id=c.id))
        contents.append(types.Content(role="user", parts=results))
    # 최대 반복 도달: tool 없이 지금까지 결과로 마무리
    r.steps.append({"type": "limit", "message": f"최대 반복 {MAX_STEPS}회 도달"})
    contents.append(_user("반복 한도에 도달했습니다. 지금까지 결과만으로 최종 답변을 작성하세요."))
    return llm.text_of(llm.generate(contents, system=system, tools=tools, tool_mode="NONE"))


# ---------- LLM 없이: 유형별 고정 계획 ----------
def run_fallback(request, intent, draft, post_id, r: Runner):
    if intent in ("duplicate_check", "writing_help"):
        body = (draft or {}).get("body") or request
        title = (draft or {}).get("title") or body[:50]  # 제목이 없으면 본문 앞부분
        dup = r.call("detect_duplicate", {"title": title, "body": body})
        sims = dup["result"]["similar_posts"] if dup["ok"] else []
        if sims:
            r.call("get_post", {"post_id": sims[0]["id"]})
        tags = r.call("suggest_tags", {"title": title, "body": body})
        level = {"high": "높음", "possible": "있음", "low": "낮음"}[dup["result"]["duplicate_level"]] if dup["ok"] else "판단 실패"
        lines = [f"## 중복 가능성\n{level}",
                 "## 관련 게시글\n" + ("\n".join(f"- [#{s['id']}] {s['title']} (유사도 {s['score']})" for s in sims) or "- 없음"),
                 "## 제안\n" + ("비슷한 글이 있는지 확인하지 못했습니다. 직접 검색해 본 뒤 올려 주세요." if not dup["ok"]
                               else f"[#{sims[0]['id']}] 글에 댓글로 추가 질문하는 것을 추천합니다." if level == "높음"
                               else "새 글로 올리되 관련 글을 본문에 링크하세요." if sims else "새 글로 올려도 좋습니다."),
                 "## 개선된 제목\n" + re.split(r"[.?!\n]", title.strip())[0][:50],
                 "## 추천 태그\n" + (", ".join(tags["result"]["tags"]) if tags["ok"] else "추천 실패")]
        return "\n\n".join(lines)
    if intent == "thread_summary":
        pid = post_id or (rag.search_posts(request, 1) or [{}])[0].get("post_id")
        out = r.call("summarize_thread", {"post_id": pid} if pid else {})
        return out["result"]["summary"] if out["ok"] else "요약할 게시글을 찾지 못했습니다."
    if intent == "weekly_report":
        today = date.today()
        out = r.call("search_posts", {"date_from": str(today - timedelta(days=7)), "date_to": str(today), "limit": 50})
        if not out["ok"]:
            return "이번 주 글을 조회하지 못했습니다."
        res = out["result"]
        return (f"이번 주 글 {res['count']}개\n\n많이 나온 태그:\n" +
                "\n".join(f"- {t}: {n}회" for t, n in res["tag_counts"].items()))
    if intent == "moderation":
        out = r.call("search_posts", {"limit": 50})
        busy = sorted(out["result"]["posts"], key=lambda p: -p.get("comment_count", 0))[:3] if out["ok"] else []
        parts = []
        for p in busy:
            s = r.call("summarize_thread", {"post_id": p["id"]})
            parts.append(f"### [#{p['id']}] {p['title']} (댓글 {p['comment_count']})\n" +
                         (s["result"]["summary"] if s["ok"] else "요약 실패"))
        return "댓글이 많은 글을 점검했습니다.\n\n" + "\n\n".join(parts)
    # qa
    r.steps.append({"type": "tool", "tool": "rag_ask", "input": {"question": request}, "ok": True, "output": ""})
    res = rag.ask(request)
    return res["answer"] + ("\n\n참고: " + ", ".join(f"[#{s['id']}] {s['title']}" for s in res["sources"]) if res["sources"] else "")


def run(request, draft=None, post_id=None):
    """draft = {"title", "body"} (작성 화면의 'AI로 점검'), post_id = 상세 화면에서 호출 시."""
    if draft:
        request = (f"{request}\n\n[작성 중인 글 초안]\n제목: {draft.get('title', '')}\n본문: {draft.get('body', '')}"
                   if request else f"이 글을 게시판에 올려도 될까요?\n제목: {draft.get('title', '')}\n본문: {draft.get('body', '')}")
    intent = classify(request, draft)
    if not draft:  # 초안 본문에 나온 번호를 대상 글로 착각하지 않게
        post_id = post_id or find_post_id(request)
    if post_id and "#" not in request:
        request += f"\n(대상 게시글: #{post_id})"
    r = Runner()
    try:
        answer, mode = run_llm(request, intent, post_id, r), "llm"
        answer = rag.check_citations(answer, r.post_ids)[0]  # tool로 본 적 없는 글 번호는 출처에서 지운다
    except llm.LLMError as e:
        r.steps.append({"type": "llm_error", "message": str(e)[:200]})
        r.seen.clear(); r.count.clear()  # LLM 단계에서 부른 tool도 fallback이 다시 부를 수 있게 (로그는 유지)
        answer = f"> LLM을 사용할 수 없어 규칙 기반으로 처리했습니다 ({str(e)[:80]})\n\n" + \
                 run_fallback(request, intent, draft, post_id, r)
        mode = "fallback"
    if r.failures:
        answer += "\n\n**실패한 tool**\n" + "\n".join(f"- {f}" for f in r.failures)
    answer += "\n\n**사용한 tool**: " + (", ".join(r.tools_used) or "없음")
    log_id = db.log_agent(request, intent, r.steps, answer, r.tools_used)
    return {"intent": intent, "intent_desc": INTENTS[intent], "answer": answer, "tools_used": r.tools_used,
            "failures": r.failures, "steps": r.steps, "mode": mode, "log_id": log_id}
