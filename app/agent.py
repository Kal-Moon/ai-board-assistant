"""Agent: 요청 유형 분류 -> 유형별 tool 선택 -> tool 호출 반복 -> 최종 답변 구성 -> 로그 저장.

반복 제한, 중복 호출 차단, tool 미사용 방지, 실패 반영, 사용한 tool 목록은 모두 코드에서 처리한다.
"""

import json
from collections import Counter
from datetime import date, timedelta

import config
import db
import llm
from tools import call_tool, clean_tags, clean_text_list, tool_definitions


# --- 요청 유형과 프롬프트 ---

DEFAULT_INTENT = "qa"

# 유형별로 쓸 수 있는 tool을 제한해서 관계없는 tool을 고르는 일을 줄인다.
INTENTS = {
    "qa": {
        "label": "게시판 질문 답변",
        "tools": ["rag_search", "search_posts", "get_post"],
        "guide": (
            "rag_search로 요청과 관련된 게시글을 찾으세요. "
            "키워드, 태그, 기간이 분명하면 search_posts를 써도 됩니다. "
            "답에 필요한 내용이 검색 결과만으로 부족하면 get_post로 본문과 댓글을 확인하세요."
        ),
        "final": '{"answer": "답변", "related_post_ids": [답변의 근거가 된 게시글 ID]}',
    },
    "duplicate_check": {
        "label": "중복 글 확인",
        "tools": ["detect_duplicate", "get_post", "suggest_tags"],
        "guide": (
            "다음 순서로 진행하세요. "
            "1) detect_duplicate에 글 초안을 넣어 비슷한 기존 게시글을 찾습니다. "
            "2) 유사도가 높은 게시글 1~2개를 get_post로 열어 실제로 같은 질문인지, 댓글에 이미 답이 있는지 확인합니다. "
            "3) suggest_tags로 초안에 어울리는 태그를 추천받습니다."
        ),
        "final": (
            '{"answer": "중복 여부 판단과 그 이유, 어떻게 하면 좋을지", '
            '"duplicate_risk": "high | medium | low", '
            '"recommendation": "new_post | comment_on_existing", '
            '"related_post_ids": [관련 게시글 ID], '
            '"improved_title": "초안 내용을 더 잘 드러내는 제목", '
            '"suggested_tags": ["태그"]}\n'
            "판단 기준: 기존 글이 같은 질문을 다루고 댓글에 답이 있으면 high와 comment_on_existing, "
            "주제는 겹치지만 초점이 다르면 medium, 비슷한 글이 없으면 low와 new_post입니다. "
            "related_post_ids에는 초안과 실제로 주제가 겹치는 게시글만 넣고, 없으면 빈 배열로 둡니다."
        ),
    },
    "writing_help": {
        "label": "글쓰기 보조",
        "tools": ["suggest_tags", "create_post_draft", "detect_duplicate"],
        "guide": (
            "suggest_tags로 태그를 추천받으세요. "
            "제목이나 본문 구성이 필요하면 create_post_draft를 사용하세요. "
            "중복 여부까지 물었을 때만 detect_duplicate를 사용하세요."
        ),
        "final": (
            '{"answer": "추천 내용 설명", "improved_title": "추천 제목", '
            '"suggested_tags": ["태그"], "body_outline": ["본문에 넣을 항목"]}'
        ),
    },
    "comment_summary": {
        "label": "댓글 요약",
        "tools": ["summarize_thread", "get_post", "search_posts", "rag_search"],
        "guide": (
            "대상 게시글 ID가 주어졌으면 summarize_thread를 바로 호출하세요. "
            "ID가 없으면 rag_search나 search_posts로 대상 게시글을 먼저 찾은 뒤 summarize_thread를 호출하세요."
        ),
        "final": '{"answer": "댓글 흐름 정리", "post_id": 게시글 ID, "summary": "요약", "key_points": ["핵심"]}',
    },
    "moderation": {
        "label": "운영자 보조",
        "tools": ["get_post", "search_posts", "rag_search"],
        "guide": (
            "대상 게시글 ID가 주어졌으면 get_post로 댓글을 읽으세요. "
            "ID가 없으면 search_posts로 최근 글을 찾고 댓글이 많은 글부터 get_post로 확인하세요. "
            "공격적인 어조, 상대를 깎아내리는 표현, 감정적인 대립이 있는 댓글을 찾으세요."
        ),
        "final": (
            '{"answer": "확인 결과", '
            '"flagged": [{"post_id": 게시글 ID, "comment_id": 댓글 ID, "reason": "문제가 되는 이유"}]}\n'
            "문제가 되는 댓글이 없으면 flagged는 빈 배열입니다. comment_id는 get_post 결과에 있는 값만 씁니다."
        ),
    },
    "weekly_report": {
        "label": "주간 리포트",
        "tools": ["search_posts", "get_post"],
        "guide": (
            "search_posts에 date_from과 date_to를 넣어 해당 기간의 글을 모두 가져오세요(limit 20). "
            "기간을 따로 말하지 않았으면 이번 주({monday} ~ {today})를 사용하세요. "
            "어떤 주제의 글이 많은지 제목과 태그로 파악하세요."
        ),
        "final": (
            '{"answer": "기간 동안 많이 나온 주제 정리", '
            '"highlights": [{"post_id": 눈에 띄는 게시글 ID}]}\n'
            "태그별 글 수는 [집계]에 있는 숫자를 그대로 사용합니다."
        ),
    },
}

CLASSIFY_PROMPT = """사용자의 요청을 아래 유형 중 하나로 분류하세요.

- qa: 게시판에 있는 글이나 내용을 찾아 달라고 하거나 학습 주제를 질문한다.
- duplicate_check: 새 글(초안)을 올려도 되는지, 비슷한 글이 이미 있는지 확인해 달라고 한다.
- writing_help: 글의 제목, 태그, 본문 구성을 추천하거나 다듬어 달라고 한다. 중복 확인은 요청하지 않는다.
- comment_summary: 특정 게시글의 댓글이나 스레드 흐름을 요약하거나 정리해 달라고 한다.
- moderation: 논쟁이 심하거나 공격적인 댓글처럼 운영자가 확인해야 할 내용이 있는지 봐 달라고 한다.
- weekly_report: 이번 주처럼 일정 기간 동안 많이 나온 주제나 동향을 알려 달라고 한다.

반드시 아래 JSON 객체 하나만 출력하세요.
{"intent": "유형 이름", "reason": "그렇게 분류한 이유 한 문장"}"""

LOOP_PROMPT = """당신은 학습 게시판의 AI 도우미 Agent입니다. 오늘은 {today}({weekday})입니다.
요청 유형: {label}

제공된 tool로 게시판 데이터를 확인한 뒤에 답해야 합니다. 데이터를 확인하지 않고 답하지 마세요.

진행 방법:
{guide}

규칙:
- 같은 tool을 같은 인자로 다시 호출하지 않습니다.
- tool이 오류를 돌려주면 인자를 고쳐 다시 시도하거나 다른 tool을 사용합니다.
- 필요한 정보가 모이면 tool 호출을 멈추고 확인한 내용을 한국어로 짧게 정리합니다."""

NUDGE_MESSAGE = "아직 tool을 사용하지 않았습니다. 먼저 tool을 호출해 게시판 데이터를 확인하세요."

FINAL_PROMPT = """당신은 학습 게시판의 AI 도우미입니다.
[사용자 요청]과 [tool 실행 기록]만 근거로 최종 답변을 만드세요.

규칙:
- tool 실행 기록에 없는 게시글이나 사실을 지어내지 않습니다.
- 실패한 tool이 있으면 무엇을 확인하지 못했는지 answer에서 알립니다.
- answer는 한국어로 3~6문장으로 씁니다. 게시글을 언급할 때는 [게시글 4]처럼 "게시글"이라는 말과 ID를 함께 씁니다.

반드시 아래 형식의 JSON 객체 하나만 출력하세요.
{schema}"""

WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


# --- 요청 유형 분류 ---

def classify(message, context):
    """요청 유형을 분류한다. 모델 응답을 해석할 수 없으면 기본 유형(qa)으로 처리한다."""
    hints = [
        f"글 초안 첨부: {'있음' if context.get('draft_body') else '없음'}",
        f"대상 게시글 ID 지정: {context['post_id'] if context.get('post_id') else '없음'}",
    ]
    user = f"[요청]\n{message}\n\n[참고]\n" + "\n".join(hints)
    reply = llm.chat(
        [{"role": "system", "content": CLASSIFY_PROMPT}, {"role": "user", "content": user}],
        json_mode=True,
    )
    data = llm.parse_json(reply.text) or {}
    intent = data.get("intent")
    if intent not in INTENTS:
        return {"intent": DEFAULT_INTENT, "reason": "분류 결과를 해석하지 못해 기본 유형으로 처리했습니다.", "fallback": True}
    reason = data.get("reason")
    return {"intent": intent, "reason": reason if isinstance(reason, str) else "", "fallback": False}


# --- 실행 기록 저장 ---

RESULT_LOG_LIMIT = 8000


def _log_dump(value, limit=None):
    if value is None:
        return None
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text[:limit] if limit else text


def _log_load(text):
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text  # 길이 제한으로 잘린 기록은 문자열 그대로 돌려준다.


def start_run(conn, request, context, chat_model, embedding_model):
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO agent_runs (request, context_json, status, chat_model, embedding_model, created_at)
            VALUES (?, ?, 'running', ?, ?, ?)
            """,
            (request, _log_dump(context), chat_model, embedding_model, db.now_iso()),
        )
    return cursor.lastrowid


def add_step(conn, run_id, step_no, kind, tool=None, args=None, result=None, ok=None):
    with conn:
        conn.execute(
            """
            INSERT INTO agent_steps (run_id, step_no, kind, tool, args_json, result_json, ok, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                step_no,
                kind,
                tool,
                _log_dump(args),
                _log_dump(result, RESULT_LOG_LIMIT),
                None if ok is None else int(ok),
                db.now_iso(),
            ),
        )


def finish_run(conn, run_id, status, intent=None, final=None):
    with conn:
        conn.execute(
            "UPDATE agent_runs SET status = ?, intent = ?, final_json = ?, finished_at = ? WHERE id = ?",
            (status, intent, _log_dump(final), db.now_iso(), run_id),
        )


def get_run(conn, run_id):
    run = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
    if run is None:
        return None
    steps = conn.execute(
        "SELECT * FROM agent_steps WHERE run_id = ? ORDER BY step_no, id", (run_id,)
    ).fetchall()
    return {
        "run_id": run["id"],
        "request": run["request"],
        "context": _log_load(run["context_json"]),
        "intent": run["intent"],
        "status": run["status"],
        "final": _log_load(run["final_json"]),
        "chat_model": run["chat_model"],
        "embedding_model": run["embedding_model"],
        "created_at": run["created_at"],
        "finished_at": run["finished_at"],
        "steps": [
            {
                "step": step["step_no"],
                "kind": step["kind"],
                "tool": step["tool"],
                "args": _log_load(step["args_json"]),
                "result": _log_load(step["result_json"]),
                "ok": None if step["ok"] is None else bool(step["ok"]),
                "created_at": step["created_at"],
            }
            for step in steps
        ],
    }


# --- 실행 루프 ---

MAX_CALLS_PER_TOOL = 3
MAX_BLOCKED_ROUNDS = 2
MESSAGE_MAX_LENGTH = 2000
DRAFT_TITLE_MAX_LENGTH = 200
DRAFT_BODY_MAX_LENGTH = 5000
TOOL_RESULT_LIMIT = 6000
RECORD_RESULT_LIMIT = 3500
RELATED_POSTS_LIMIT = 5
RISK_LEVELS = ("high", "medium", "low")
RECOMMENDATIONS = ("new_post", "comment_on_existing")


class AgentInputError(ValueError):
    """요청 본문이 잘못되었을 때."""


def _clean_context(context):
    if context is None:
        return {}
    if not isinstance(context, dict):
        raise AgentInputError("context 값은 객체여야 합니다.")
    cleaned = {}
    for key, limit in (("draft_title", DRAFT_TITLE_MAX_LENGTH), ("draft_body", DRAFT_BODY_MAX_LENGTH)):
        value = context.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise AgentInputError(f"context.{key} 값은 문자열이어야 합니다.")
        if len(value.strip()) > limit:
            raise AgentInputError(f"context.{key} 값은 {limit}자 이하여야 합니다.")
        if value.strip():
            cleaned[key] = value.strip()
    post_id = context.get("post_id")
    if post_id is not None:
        if isinstance(post_id, bool) or not isinstance(post_id, int) or post_id <= 0:
            raise AgentInputError("context.post_id 값은 양의 정수여야 합니다.")
        cleaned["post_id"] = post_id
    return cleaned


def _clean_message(message):
    if not isinstance(message, str) or not message.strip():
        raise AgentInputError("message 값은 비어 있을 수 없습니다.")
    if len(message.strip()) > MESSAGE_MAX_LENGTH:
        raise AgentInputError(f"message 값은 {MESSAGE_MAX_LENGTH}자 이하여야 합니다.")
    return message.strip()


def _request_text(message, context):
    parts = [f"[사용자 요청]\n{message}"]
    if context.get("draft_body") or context.get("draft_title"):
        parts.append(
            f"[글 초안]\n제목: {context.get('draft_title') or '(없음)'}\n본문: {context.get('draft_body') or '(없음)'}"
        )
    if context.get("post_id"):
        parts.append(f"[대상 게시글 ID]\n{context['post_id']}")
    return "\n\n".join(parts)


def _this_week():
    today = date.today()
    return today - timedelta(days=today.weekday()), today


def _default_call(intent, message, context):
    """모델이 tool을 호출하지 않을 때 코드에서 직접 실행할 기본 tool."""
    draft_body = context.get("draft_body") or message
    post_id = context.get("post_id")
    monday, today = _this_week()
    if intent == "duplicate_check":
        return "detect_duplicate", {"title": context.get("draft_title"), "body": draft_body}
    if intent == "writing_help":
        return "suggest_tags", {"title": context.get("draft_title"), "body": draft_body}
    if intent == "comment_summary" and post_id:
        return "summarize_thread", {"post_id": post_id}
    if intent == "moderation" and post_id:
        return "get_post", {"post_id": post_id}
    if intent in ("weekly_report", "moderation"):
        return "search_posts", {"date_from": monday.isoformat(), "date_to": today.isoformat(), "limit": 20}
    return "rag_search", {"query": message}


def _call_key(name, args):
    return name, json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)


def _dump(value, limit):
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + " ...(생략)"


class _Run:
    """한 번의 Agent 실행 상태."""

    def __init__(self, conn, run_id, intent, message, context):
        self.conn = conn
        self.run_id = run_id
        self.intent = intent
        self.message = message
        self.context = context
        self.allowed = INTENTS[intent]["tools"]
        self.records = []  # 실제로 실행한 tool 호출 기록
        self.steps = []
        self.seen_calls = set()
        self.call_counts = Counter()
        self.forced_count = 0

    def add_step(self, kind, tool=None, args=None, result=None, ok=None, **extra):
        step_no = len(self.steps) + 1
        add_step(self.conn, self.run_id, step_no, kind, tool, args, result, ok)
        fields = {"tool": tool or None, "args": args, "ok": ok}
        self.steps.append({"step": step_no, "kind": kind, **{k: v for k, v in fields.items() if v is not None}, **extra})

    def execute(self, name, args, forced=False):
        """가드를 통과한 tool 호출을 실행하고 모델에 돌려줄 결과를 만든다."""
        key = _call_key(name, args)
        if name not in self.allowed:
            result = {
                "ok": False,
                "tool": name,
                "error": {
                    "code": "NOT_ALLOWED",
                    "message": f"이 요청 유형에서는 {name}을(를) 사용할 수 없습니다. 사용 가능: {', '.join(self.allowed)}",
                },
            }
            self.records.append({"tool": name, "args": args, **result})
            self.add_step("tool_call", name, args, result, False, error=result["error"])
            return result, False
        reason = (
            "같은 인자로 이미 호출했습니다. 이전 결과를 사용하세요." if key in self.seen_calls
            else f"{name}은(는) 한 요청에서 최대 {MAX_CALLS_PER_TOOL}번까지만 호출할 수 있습니다."
            if self.call_counts[name] >= MAX_CALLS_PER_TOOL
            else None
        )
        if reason:
            result = {"ok": False, "tool": name, "error": {"code": "BLOCKED", "message": reason}}
            self.add_step("blocked", name, args, result, False, reason=reason)
            return result, True

        self.seen_calls.add(key)
        self.call_counts[name] += 1
        result = call_tool(self.conn, name, args, caller="agent", run_id=self.run_id)
        self.records.append({"tool": name, "args": args, **result})
        extra = {"forced": True} if forced else {}
        if not result["ok"]:
            extra["error"] = result["error"]
        self.add_step("tool_call", name, args, result, result["ok"], **extra)
        return result, False

    @property
    def tools_used(self):
        return list(dict.fromkeys(record["tool"] for record in self.records if record["ok"]))

    @property
    def failures(self):
        return [
            {"tool": record["tool"], "code": record["error"]["code"], "message": record["error"]["message"]}
            for record in self.records
            if not record["ok"]
        ]

    def data(self, tool):
        """해당 tool의 성공한 호출 결과를 실행 순서대로 돌려준다."""
        return [record["data"] for record in self.records if record["ok"] and record["tool"] == tool]


def _force_default(run):
    name, args = _default_call(run.intent, run.message, run.context)
    args = {key: value for key, value in args.items() if value is not None}
    result, _ = run.execute(name, args, forced=True)
    run.forced_count += 1
    return llm.ToolCall(id=f"forced-{run.forced_count}", name=name, args=args), result


def _loop(run):
    """모델이 tool을 고르고 실행하는 반복. 종료 상태와 모델의 마지막 문장을 돌려준다."""
    monday, today = _this_week()
    spec = INTENTS[run.intent]
    system = LOOP_PROMPT.format(
        today=today.isoformat(),
        weekday=WEEKDAYS[today.weekday()],
        label=spec["label"],
        guide=spec["guide"].format(monday=monday.isoformat(), today=today.isoformat()),
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": _request_text(run.message, run.context)},
    ]
    definitions = tool_definitions(run.allowed)
    nudged = False
    blocked_rounds = 0

    for _ in range(config.AGENT_MAX_STEPS):
        reply = llm.chat(messages, definitions)

        if not reply.tool_calls:
            if run.records:
                return "done", reply.text
            if not nudged:
                # tool 없이 답하려 하면 한 번 더 요구한다.
                nudged = True
                run.add_step("nudge")
                messages.append({"role": "assistant", "content": reply.text or "(tool 호출 없음)"})
                messages.append({"role": "user", "content": NUDGE_MESSAGE})
                continue
            # 그래도 호출하지 않으면 유형별 기본 tool을 코드에서 직접 실행한다.
            call, result = _force_default(run)
            messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": _dump(result, TOOL_RESULT_LIMIT)})
            continue

        messages.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
        all_blocked = True
        for call in reply.tool_calls:
            result, blocked = run.execute(call.name, call.args)
            all_blocked = all_blocked and blocked
            messages.append({"role": "tool", "tool_call_id": call.id, "content": _dump(result, TOOL_RESULT_LIMIT)})

        # 차단된 호출만 계속 반복하면 더 진행하지 않는다.
        blocked_rounds = blocked_rounds + 1 if all_blocked else 0
        if blocked_rounds >= MAX_BLOCKED_ROUNDS:
            return "done", ""

    # 반복 횟수를 다 쓰고도 tool을 한 번도 실행하지 못했으면 기본 tool을 실행한다.
    if not run.records:
        _force_default(run)
    return "max_steps", ""


def _seen_posts(run):
    """tool 결과에 실제로 나온 게시글만 모은다. 모델이 말한 게시글 ID는 이 범위 안에서만 인정한다."""
    posts = {}

    def remember(post_id, title, score=None):
        entry = posts.setdefault(post_id, {"post_id": post_id, "title": title})
        if score is not None and score > entry.get("score", -1):
            entry["score"] = score

    for record in run.records:
        if not record["ok"]:
            continue
        data = record["data"]
        for item in data.get("candidates", []) + data.get("results", []):
            remember(item["post_id"], item["title"], item["score"])
        for item in data.get("posts", []):
            remember(item["post_id"], item["title"])
        if "post" in data:
            remember(data["post"]["id"], data["post"]["title"])
        if record["tool"] == "summarize_thread":
            remember(data["post_id"], data["title"])
    return posts


def _as_id(value):
    """모델이 준 ID 값을 정수로 바꾼다. 정수로 볼 수 없으면 None."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return int(value.strip()) if isinstance(value, str) and value.strip().isdigit() else None


def _related_posts(run, final, seen):
    ids = final.get("related_post_ids")
    if isinstance(ids, list):
        # 모델이 빈 목록을 주면 관련 글이 없다는 판단으로 받아들인다.
        chosen = [seen[post_id] for post_id in map(_as_id, ids) if post_id in seen]
    else:
        # 모델이 목록을 주지 않았으면 유사도 검색에 나온 게시글을 점수순으로 쓴다.
        chosen = sorted((post for post in seen.values() if "score" in post), key=lambda post: -post["score"])
    unique = list({post["post_id"]: post for post in chosen}.values())
    return unique[:RELATED_POSTS_LIMIT]


def _text(value, default=""):
    return value.strip() if isinstance(value, str) and value.strip() else default


def _suggested_tags(run, final):
    if suggested := run.data("suggest_tags"):
        return suggested[-1]["tags"]
    if drafted := [data["tags"] for data in run.data("create_post_draft") if data["tags"]]:
        return drafted[-1]
    return clean_tags(final.get("suggested_tags"), [], 5)


def _weekly_stats(run):
    posts = {}
    for data in run.data("search_posts"):
        for post in data["posts"]:
            posts[post["post_id"]] = post
    counts = Counter(tag for post in posts.values() for tag in post["tags"])
    top_tags = [{"tag": tag, "count": count} for tag, count in counts.most_common(5)]
    ranged = [r["args"] for r in run.records if r["ok"] and r["tool"] == "search_posts"
              and (r["args"].get("date_from") or r["args"].get("date_to"))]
    period = f"{ranged[0].get('date_from') or '처음'} ~ {ranged[0].get('date_to') or '오늘'}" if ranged else None
    return {"period": period, "post_count": len(posts), "top_tags": top_tags}


def _build_result(run, final):
    """유형별 result를 만든다. 실행 기록으로 채울 수 있는 값은 모델 출력보다 실행 기록을 우선한다."""
    intent = run.intent
    seen = _seen_posts(run)

    if intent == "qa":
        return {"related_posts": _related_posts(run, final, seen)}

    if intent == "duplicate_check":
        detected = run.data("detect_duplicate")
        risk = final.get("duplicate_risk")
        if risk not in RISK_LEVELS:
            risk = detected[-1]["level"] if detected else "low"
        recommendation = final.get("recommendation")
        if recommendation not in RECOMMENDATIONS:
            recommendation = "comment_on_existing" if risk == "high" else "new_post"
        return {
            "duplicate_risk": risk,
            "recommendation": recommendation,
            "related_posts": _related_posts(run, final, seen),
            "improved_title": _text(final.get("improved_title"), run.context.get("draft_title", ""))[:200],
            "suggested_tags": _suggested_tags(run, final),
        }

    if intent == "writing_help":
        drafts = run.data("create_post_draft")
        draft = drafts[-1] if drafts else {}
        return {
            "improved_title": _text(final.get("improved_title"), draft.get("title", ""))[:200],
            "suggested_tags": _suggested_tags(run, final),
            "body_outline": draft.get("body_outline") or clean_text_list(final.get("body_outline"), 6),
        }

    if intent == "comment_summary":
        target = run.context.get("post_id")
        # 대상 글이 정해져 있으면 그 글의 요약만 결과로 쓴다. 모델이 다른 글을 찾아 요약해도 보여 주지 않는다.
        summaries = [data for data in run.data("summarize_thread") if target in (None, data["post_id"])]
        if summaries:
            summary = summaries[-1]
            return {
                "post_id": summary["post_id"],
                "title": summary["title"],
                "summary": summary["summary"],
                "key_points": summary["key_points"],
                "comment_count": summary["comment_count"],
            }
        post_id = _as_id(final.get("post_id"))
        if target is not None and post_id != target:
            return {"post_id": None, "title": None, "summary": "", "key_points": []}
        return {
            "post_id": post_id if post_id in seen else None,
            "title": seen[post_id]["title"] if post_id in seen else None,
            "summary": _text(final.get("summary")),
            "key_points": clean_text_list(final.get("key_points"), 5),
        }

    if intent == "moderation":
        comments = {}
        for data in run.data("get_post"):
            for comment in data["post"]["comments"]:
                comments[(data["post"]["id"], comment["id"])] = comment
        flagged = []
        for item in final.get("flagged") if isinstance(final.get("flagged"), list) else []:
            if not isinstance(item, dict):
                continue
            post_id, comment_id = _as_id(item.get("post_id")), _as_id(item.get("comment_id"))
            comment = comments.get((post_id, comment_id))
            if comment is None:
                continue
            flagged.append(
                {
                    "post_id": post_id,
                    "comment_id": comment_id,
                    "author": comment["author"],
                    "excerpt": comment["body"][:120],
                    "reason": _text(item.get("reason")),
                }
            )
        return {"flagged": flagged, "checked_post_ids": sorted({post_id for post_id, _ in comments})}

    stats = _weekly_stats(run)
    highlights = []
    for item in final.get("highlights") if isinstance(final.get("highlights"), list) else []:
        post_id = _as_id(item.get("post_id") if isinstance(item, dict) else item)
        if post_id in seen and post_id not in [highlight["post_id"] for highlight in highlights]:
            highlights.append({"post_id": post_id, "title": seen[post_id]["title"]})
    return {**stats, "highlights": highlights[:RELATED_POSTS_LIMIT]}


def _final_answer(run, last_text):
    """tool 실행 기록을 바탕으로 최종 답변 JSON을 받는다."""
    lines = []
    for index, record in enumerate(run.records, start=1):
        call = f"{index}. {record['tool']}({json.dumps(record['args'], ensure_ascii=False, default=str)})"
        if record["ok"]:
            lines.append(f"{call} -> 성공: {_dump(record['data'], RECORD_RESULT_LIMIT)}")
        else:
            lines.append(f"{call} -> 실패: {record['error']['code']} - {record['error']['message']}")
    user = f"{_request_text(run.message, run.context)}\n\n[tool 실행 기록]\n" + ("\n".join(lines) or "(없음)")
    if run.intent == "weekly_report":
        user += f"\n\n[집계]\n{json.dumps(_weekly_stats(run), ensure_ascii=False)}"

    system = FINAL_PROMPT.format(schema=INTENTS[run.intent]["final"])
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for _ in range(2):
        reply = llm.chat(messages, json_mode=True)
        final = llm.parse_json(reply.text)
        if final is not None:
            return final
        last_text = reply.text or last_text
    # JSON을 받지 못하면 모델이 쓴 문장을 그대로 답변으로 쓴다.
    return {"answer": last_text}


def _answer_text(final, failures):
    answer = _text(final.get("answer"), "요청을 처리했지만 답변 문장을 만들지 못했습니다. 아래 결과를 참고하세요.")
    if failures:
        notes = "; ".join(f"{failure['tool']} ({failure['code']}: {failure['message']})" for failure in failures)
        answer += f"\n\n일부 tool 호출이 실패했습니다: {notes}"
    return answer


def run_agent(conn, message, context=None):
    """자연어 요청을 받아 Agent를 실행하고 응답 객체를 돌려준다.

    입력이 잘못되면 AgentInputError, LLM 호출이 실패하면 llm.LLMError를 던진다.
    """
    message = _clean_message(message)
    context = _clean_context(context)
    run_id = start_run(conn, message, context, config.CHAT_MODEL, config.EMBEDDING_MODEL)
    intent = None
    try:
        classified = classify(message, context)
        intent = classified["intent"]
        run = _Run(conn, run_id, intent, message, context)
        run.add_step("classify", result=classified, intent=intent, reason=classified["reason"])

        status, last_text = _loop(run)
        final = _final_answer(run, last_text)
        response = {
            "run_id": run_id,
            "intent": intent,
            "status": status,
            "answer": _answer_text(final, run.failures),
            "result": _build_result(run, final),
            "tools_used": run.tools_used,
            "failures": run.failures,
            "model": config.CHAT_MODEL,
        }
        run.add_step("final", result=response)
        response["steps"] = run.steps
    except Exception as error:
        finish_run(conn, run_id, "error", intent, {"error": str(error)})
        raise
    finish_run(conn, run_id, status, intent, response)
    return response
