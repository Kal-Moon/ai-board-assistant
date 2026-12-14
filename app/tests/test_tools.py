"""MCP tool / RAG / Agent 자체 점검. 실행: python app/tests/test_tools.py  (임시 DB 사용, LLM 없어도 통과)"""
import os
import sys
import tempfile
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["BOARD_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["GEMINI_API_KEY"] = ""  # LLM과 임베딩 없이(fallback 경로) 검사: 무료 한도를 쓰지 않도록

import agent  # noqa: E402
import db  # noqa: E402
import llm  # noqa: E402
import mcp_tools  # noqa: E402
import rag  # noqa: E402
import seed  # noqa: E402
from app import app  # noqa: E402
from google.genai import errors  # noqa: E402

seed.seed()
rag.rebuild()
call = mcp_tools.call_tool

# RAG: chunk 분할과 검색
assert len(rag.chunk_text("가" * 700)) == 3
assert rag.search_posts("프로세스와 스레드 차이")[0]["post_id"] == 1
assert rag.ask("김치찌개 맛있게 끓이는 법")["insufficient"] is True
real_ask, sent = llm.ask, []
llm.ask = lambda system, prompt, *a: sent.append(prompt) or "답변"
shown = rag.ask("프로세스와 스레드 차이")["sources"]
llm.ask = real_ask
assert shown and all(c in sent[0] for s in shown for c in s["chunks"])  # 화면의 근거 = LLM이 읽은 글

# tool 성공
assert call("get_post", {"post_id": 1})["result"]["title"].startswith("프로세스")
assert call("search_posts", {"tag": "pintos", "limit": 10})["result"]["count"] == 4
week = call("search_posts", {"date_from": "2026-12-07", "date_to": "2026-12-11", "limit": 50})["result"]
assert week["count"] > 5 and "RAG" in week["tag_counts"]
dup = call("detect_duplicate", {"title": "프로세스와 스레드 차이, 문맥 교환 비용이 헷갈립니다"})["result"]
assert dup["duplicate_level"] == "high" and dup["similar_posts"][0]["id"] in (1, 2, 29)
assert "운영체제" in call("suggest_tags", {"title": "스레드 문맥 교환 비용"})["result"]["tags"]
udp = call("suggest_tags", {"title": "TCP와 UDP"})["result"]["tags"]
assert "TCP" in udp and not {"DP", "C"} & set(udp)

# 입력 검증 / 오류 응답
for name, args, code in [
    ("get_post", {}, "INVALID_INPUT"),
    ("get_post", {"post_id": "1"}, "INVALID_INPUT"),
    ("get_post", {"post_id": 0}, "INVALID_INPUT"),
    ("get_post", {"post_id": 9999}, "NOT_FOUND"),
    ("search_posts", {"date_from": "12월 1일"}, "INVALID_INPUT"),
    ("search_posts", {"date_from": "20261207"}, "INVALID_INPUT"),
    ("search_posts", {"date_from": "2026-12-07T00:00:00"}, "INVALID_INPUT"),
    ("search_posts", {"limit": 500}, "INVALID_INPUT"),
    ("search_posts", {"evil": 1}, "INVALID_INPUT"),
    ("no_such_tool", {}, "UNKNOWN_TOOL"),
]:
    out = call(name, args)
    assert out == {"ok": False, "error": {"code": code, "message": out["error"]["message"]}}, (name, args, out)

# 호출 로그
logs = db.recent_logs("tool_logs", 100)
assert len(logs) == 16 and any(not log["ok"] for log in logs)

# Agent 가드: 같은 tool+입력 반복 차단, 같은 tool 횟수 제한
r = agent.Runner()
assert r.call("get_post", {"post_id": 1})["ok"]
assert r.call("get_post", {"post_id": 1})["error"]["code"] == "DUPLICATE_CALL"
r.call("get_post", {"post_id": 2}); r.call("get_post", {"post_id": 3})
assert r.call("get_post", {"post_id": 4})["error"]["code"] == "TOO_MANY_CALLS"
assert r.tools_used == ["get_post"]

# Agent 분류
assert agent.classify("이 질문을 새 글로 올려도 될까?") == "duplicate_check"
assert agent.classify("제목과 태그를 추천해줘") == "writing_help"
assert agent.classify("이 게시글 댓글 흐름을 정리해줘") == "thread_summary"
assert agent.classify("논쟁이 심한 댓글이 있는지 봐줘") == "moderation"
assert agent.classify("이번 주 많이 나온 주제를 알려줘") == "weekly_report"
assert agent.classify("프로세스와 스레드 차이를 설명한 글을 찾아줘") == "qa"
assert agent.classify("운영체제 문맥 교환 설명한 글 찾아줘") == "qa"
assert agent.find_post_id("#16 게시글 요약") == 16 and agent.find_post_id("3번 글") == 3
assert agent.find_post_id("문제를 3번 틀렸습니다") is None and agent.find_post_id("C#8 문법") is None

# Agent 실행 (LLM 실패 시 fallback 경로) — 결과 형식과 로그 저장
res = agent.run("", draft={"title": "문맥 교환 비용", "body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 헷갈립니다."})
assert res["tools_used"] and "사용한 tool" in res["answer"] and res["log_id"]
assert db.recent_logs("agent_logs", 1)[0]["id"] == res["log_id"]

# 초안 입력: 타입 검사, 제목 없는 긴 본문, 본문 속 번호
web = app.test_client()
assert web.post("/api/agent/run", json={"draft": {"title": 123}}).status_code == 400
assert web.post("/api/agent/run", json={"draft": {"title": " ", "body": ""}}).status_code == 400
res = web.post("/api/agent/run", json={"draft": {"title": "", "body": "#3 이분 탐색에서 자꾸 틀립니다. " * 30}}).get_json()
assert not res["failures"] and "대상 게시글" not in db.recent_logs("agent_logs", 1)[0]["request"]

# 다른 프로세스가 글을 쓴 것처럼 DB만 바꿔도 검색에 나온다. 긴 글 하나가 결과를 독차지하지 않는다
long_id = db.create_post("긴 글", "프로세스 스레드 문맥 교환 " * 320, "t", [])
hits = rag.search_posts("프로세스와 스레드 문맥 교환")
assert long_id in [h["post_id"] for h in hits] and len(hits) == 5
assert all(len(h["chunks"]) <= rag.CHUNKS_PER_POST for h in hits)


# Gemini 응답 흉내: 빈 응답, 한도 초과 뒤 차단, 최대 반복
class FakeModels:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def generate_content(self, config, **_):
        self.calls += 1
        assert llm.GUARD in config.system_instruction  # 모든 LLM 호출에 글 속 명령을 무시하라는 규칙이 붙는다
        return self.reply()


def fake_llm(reply):
    models = FakeModels(reply)
    llm._client, llm._blocked_until = NS(models=models), 0
    return models


def reply_with(**part):
    part = NS(**{"text": None, "thought": None, "function_call": None, **part})
    return NS(candidates=[NS(content=NS(parts=[part]), finish_reason="STOP")])


def quota_error():
    raise errors.ClientError(429, {"error": {"message": "quota"}})


def fails():
    try:
        llm.ask("", "")
    except llm.LLMError:
        return True


fake_llm(lambda: reply_with(text=""))
assert fails()
assert call("summarize_thread", {"post_id": 1})["result"]["mode"] == "fallback"
limited = fake_llm(quota_error)
assert fails() and fails() and limited.calls == 1  # 두 번째는 부르지 않고 바로 실패
loop = fake_llm(lambda: reply_with(function_call=NS(name="get_post", args={"post_id": 1}, id="x")))
r = agent.Runner()
try:
    agent.run_llm("질문", "qa", None, r)
except llm.LLMError:
    pass
assert loop.calls == agent.MAX_STEPS + 1 and r.count == {"get_post": 1} and r.steps[-1]["type"] == "limit"
llm._client, llm._blocked_until = None, 0

# 비슷한 글: 자기 자신은 빼고, 없는 글이면 빈 목록 (여기서는 TF-IDF)
near = rag.similar_posts(2)
assert near[0]["id"] == 29 and 2 not in [h["id"] for h in near] and len(near) <= 3
assert rag.similar_posts(9999) == []

# 의미 임베딩 경로: 가짜 임베딩으로 캐시와 TF-IDF 대체를 확인 (API 호출 없음)
assert rag.search_posts("스레드")[0]["mode"] == "tfidf"
sent, real_embed = [], llm.embed


def fake_embed(texts, task):
    sent.append((task, len(texts)))
    return [[1.0, 0.0] if "다익스트라" in t or t == "최단 경로" else [0.0, 1.0] for t in texts]


llm.embed = fake_embed
rag.rebuild()
hits = rag.search_posts("최단 경로")  # 글자가 안 겹쳐도 벡터가 같으면 찾는다
assert hits[0]["post_id"] == 10 and hits[0]["mode"] == "embedding"
assert rag.reaches(hits[0], "high") and not rag.reaches(hits[-1])
n_chunks = len(rag.index().chunks)
assert sent == [("RETRIEVAL_DOCUMENT", n_chunks), ("RETRIEVAL_QUERY", 1)]
db.create_post("새 글", "본문", "t", [])
rag.rebuild()
rag.search_posts("최단 경로")
assert rag.similar_posts(1)[0]["mode"] == "embedding"  # 저장된 벡터만 쓰므로 아래 호출 수가 늘지 않는다
assert sent[2:] == [("RETRIEVAL_DOCUMENT", 1)]  # 새 chunk만 임베딩하고, 같은 질문은 다시 부르지 않는다

llm.embed = real_embed  # 키가 없으니 LLMError -> 새 질문은 TF-IDF로
assert rag.search_posts("프로세스와 스레드 차이가 뭔가요")[0]["mode"] == "tfidf"

print("all tests passed")
