"""Agent 루프 규칙 (설계 §10, §12.2의 12개와 추가 항목). 가짜 LLM: 문장 대신 실행 횟수와 steps를 본다."""
import json

import config
from ai import agent, llm_client, rag
from db import database
from tests.fake_llm import ScriptExhausted, fresh_db, tool_call, tool_calls

QA = '{"type": "board_qa"}'
DRAFT = {"title": "", "body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"}
SUGGEST_OK = '{"title_candidates": ["문맥 교환 비용은 왜 스레드 쪽이 작나요?"], "tags": ["운영체제", "프로세스", "스레드", "문맥교환"]}'


def run_steps(res, kind=None):
    steps = json.loads(database.agent_log(res["trace_id"])["steps_json"])
    return [s for s in steps if kind is None or s["kind"] == kind]


def loop_calls(fake):
    return [c for c in fake.calls if c["tools"]]


def test_01_same_args_blocked():
    fresh_db(script=[QA, tool_call("get_post", post_id=7), tool_call("get_post", post_id=7), "답변"])
    res = agent.run_agent("7번 글 내용 알려줘")
    executed = [s for s in run_steps(res) if s.get("tool") == "get_post" and s["kind"] == "model"]
    blocked = run_steps(res, "blocked")
    assert len(executed) == 1
    assert [b["reason"] for b in blocked] == ["duplicate_args"] and blocked[0]["status"] == "blocked_repeat"
    assert [r["status"] for r in database.tool_logs(res["trace_id"])] == ["success", "blocked_repeat"]


def test_02_per_tool_limit():
    fresh_db(script=[QA, tool_call("search_posts", keyword="a"), tool_call("search_posts", keyword="b"),
                     tool_call("search_posts", keyword="c"), "답변"])
    res = agent.run_agent("글을 찾아줘")
    assert len(run_steps(res, "model")) == 2
    assert [b["reason"] for b in run_steps(res, "blocked")] == ["per_tool_limit"]


def test_03_max_steps_then_wrap_up_without_tools():
    script = [QA] + [tool_call("get_post", post_id=i) for i in range(1, 7)]
    fake = fresh_db(script=script)
    res = agent.run_agent("글들을 보여줘")
    assert len(loop_calls(fake)) == 5
    assert len(fake.calls) == 1 + 5 + 1 and fake.calls[-1]["tools"] == []  # 분류 + 루프 5 + 마무리 1
    assert res["stop_reason"] == "max_steps"
    assert res["answer"].startswith(f"단계 상한({config.MAX_STEPS})에 도달해")
    assert fake.calls[1]["tool_choice"] == "required" and fake.calls[2]["tool_choice"] == "auto"


def test_04_required_tool_supplemented():
    fake = fresh_db(script=[tool_call("detect_duplicate", top_k=3), "중복 가능성이 높습니다", SUGGEST_OK, "최종 답변"])
    res = agent.run_agent("", mode="draft_review", draft=DRAFT)
    sup = run_steps(res, "supplemented")
    assert [(s["tool"], s["status"]) for s in sup] == [("suggest_tags", "success")]
    assert res["used_tools"] == ["detect_duplicate", "suggest_tags"]
    assert "최종 답변" in res["answer"] and fake.calls[-1]["tools"] == []  # 보충 결과를 마무리 호출이 반영
    assert res["structured_result"]["improved_title"] == "문맥 교환 비용은 왜 스레드 쪽이 작나요?"


def test_05_forced_default_tool_on_step_1():
    fresh_db(script=[QA, "바로 답합니다", "검색 결과로 답합니다"])
    res = agent.run_agent("다익스트라 음수 간선 글을 찾아줘")
    forced = run_steps(res, "forced")
    assert [(s["tool"], s["step"]) for s in forced] == [("rag_search", 1)]
    assert res["stop_reason"] == "final_answer" and res["used_tools"] == ["rag_search"]


def test_06_failure_section_in_answer():
    fresh_db(script=[QA, tool_call("get_post", post_id=9999), "그 글은 없습니다"])
    res = agent.run_agent("글 하나 보여줘")
    assert "실패한 tool: get_post — NOT_FOUND (9999번 게시글이 없습니다)" in res["answer"]
    assert res["used_tools"] == ["get_post"] and res["failures"][0]["error_code"] == "NOT_FOUND"


def test_07_disallowed_tool_then_supplement():
    fresh_db(script=[QA, tool_call("summarize_thread", post_id=1), "답변", "보충 뒤 답변"])
    res = agent.run_agent("프로세스 글 찾아줘")
    blocked = run_steps(res, "blocked")
    assert blocked[0]["reason"] == "tool_not_allowed" and blocked[0]["status"] == "validation_error"
    assert [s["tool"] for s in run_steps(res, "supplemented")] == ["rag_search"]
    assert res["used_tools"] == ["rag_search"]


def test_08_no_evidence_replacement_only_after_rag_search():
    fresh_db(script=[QA, tool_call("rag_search", query="양자 컴퓨터 큐비트 에러 정정 알고리즘"), "큐비트는 이렇게 동작합니다"])
    res = agent.run_agent("양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘")
    assert res["answer"].startswith(rag.NO_EVIDENCE) and res["references"] == []
    fresh_db(script=[QA, tool_call("search_posts", keyword="양자"), "검색 목록으로 답합니다"])
    res = agent.run_agent("양자 글 목록")
    assert res["answer"].startswith("검색 목록으로 답합니다")


def test_09_draft_args_are_pinned():
    fresh_db(script=[tool_call("detect_duplicate", body="다른 글", title="딴 제목"), tool_call("suggest_tags", body="x"),
                     SUGGEST_OK, "답변"])
    res = agent.run_agent("", mode="draft_review", draft=DRAFT)
    for s in run_steps(res, "model"):
        assert s["args"]["body"] == DRAFT["body"] and s["args"]["title"] == ""
    assert "다른 글" not in json.dumps(database.tool_logs(res["trace_id"]), ensure_ascii=False)


def test_10_missing_post_id_skips_loop():
    fake = fresh_db(script=[])
    res = agent.run_agent("", mode="thread_summary")
    assert fake.calls == []
    steps = run_steps(res, "missing_input")
    assert [(s["tool"], s["status"]) for s in steps] == [("summarize_thread", "validation_error")]
    assert res["stop_reason"] == "missing_input" and res["failures"][0]["error_code"] == "VALIDATION_ERROR"
    assert res["warnings"] == []  # 코드가 쓴 안내문의 "3번 게시글"을 인용으로 잡지 않는다


def test_11_citation_check():
    fresh_db(script=[tool_call("summarize_thread", post_id=9999), "9999번 게시글은 없습니다. 비슷한 내용은 #12를 보세요."])
    res = agent.run_agent("9999번 게시글을 요약해줘", mode="thread_summary")
    assert res["warnings"] == ["citation_mismatch: #12"]


def test_11b_search_posts_numbers_are_not_mismatch():
    """writing_assist에서 search_posts 목록의 글을 인용해도 경고하지 않는다. 목록에 없는 번호만 경고, references는 그대로 비어 있다."""
    fresh_db(index=False)
    ids = [p["id"] for p in database.list_posts(q="회고", limit=10)]
    assert len(ids) >= 2 and 777 not in ids
    fresh_db(script=['{"type": "writing_assist"}', tool_call("search_posts", keyword="회고"), "초안 답변", SUGGEST_OK,
                     f"참고할 회고 글: #{ids[0]}, #{ids[1]}. 그리고 #777"])
    res = agent.run_agent("회고 글을 쓰려는데 제목이랑 태그 추천해줘")
    assert res["request_type"] == "writing_assist" and res["used_tools"] == ["search_posts", "suggest_tags"]
    assert res["warnings"] == ["citation_mismatch: #777"]
    assert res["references"] == []


def test_12_suggest_tags_output_violation():
    fresh_db(script=[tool_call("detect_duplicate"), tool_call("suggest_tags"),
                     '{"title_candidates": ["t"], "tags": ["a", "b", "c", "d", "e", "f", "g"]}', "답변"])
    res = agent.run_agent("", mode="draft_review", draft=DRAFT)
    assert [(f["tool"], f["error_code"]) for f in res["failures"]] == [("suggest_tags", "EXECUTION_ERROR")]
    sr = res["structured_result"]
    assert sr["improved_title"] is None and sr["tags"] is None and sr["duplicate_level"] == "high"
    assert sr["recommendation"].startswith("기존 글 #")


def test_index_missing_warning():
    fresh_db(script=[QA, tool_call("rag_search", query="프로세스와 스레드"), "답변"])
    database.replace_chunks(5, [], [], config.EMBED_MODEL)
    res = agent.run_agent("프로세스와 스레드 글")
    assert "index_missing: 1개" in res["warnings"]


def test_trace_1_integration_scenario():
    fake = fresh_db(script=[tool_call("detect_duplicate", top_k=3), tool_call("get_post", post_id=2),
                            tool_call("get_post", post_id=2), tool_call("suggest_tags"), SUGGEST_OK, "#2 글과 겹칩니다."])
    res = agent.run_agent("", mode="draft_review", draft=DRAFT)
    assert set(res["structured_result"]) == {"duplicate_level", "related_posts", "recommendation", "improved_title",
                                             "tags", "used_tools", "reason"}
    assert res["used_tools"] == ["detect_duplicate", "get_post", "suggest_tags"]
    assert res["stop_reason"] == "final_answer" and res["warnings"] == []
    assert len(loop_calls(fake)) == 5  # 분류 0 + 루프 5 + 마무리 0 (suggest_tags 안쪽 호출은 tools가 비어 따로 센다)
    log = database.agent_log(res["trace_id"])
    assert json.loads(log["response_json"])["llm_calls"] == {"chat": 6, "embed": 1}


def test_trace_3_weekly_report_defaults():
    fresh_db(script=['{"type": "weekly_report"}', "바로 답", "주제 순위: 운영체제"])
    res = agent.run_agent("이번 주 게시판에 가장 많이 나온 주제와 핵심 질문을 정리해줘")
    forced = run_steps(res, "forced")[0]
    assert forced["tool"] == "search_posts" and forced["args"] == {"days": 7, "limit": 20}
    assert res["references"] == []  # search_posts 목록은 참고 글로 넣지 않는다


def test_classify_fallbacks():
    fresh_db(script=['{"type": "summary"}', "분류 불가", '{"type": "writing_assist"}', '{"type": ["board_qa"]}'])
    assert agent.classify("이번 주 주제를 정리해줘", None)[0] == "weekly_report"  # 목록 밖 값 → 키워드
    assert agent.classify("3번 글 흐름", None)[:2] == ("thread_summary", 3)        # JSON 아님 → 키워드
    assert agent.classify("아무 문장", None)[0] == "writing_assist"              # LLM 값 사용
    assert agent.classify("이번 주 많이 나온 주제", None)[0] == "weekly_report"   # 목록 값 → 키워드 (예전에는 TypeError)
    assert agent.classify("", "draft_review") == ("duplicate_check", None, "mode")
    assert agent.normalize({"keyword": " Thread ", "limit": 5}) == agent.normalize({"limit": 5, "keyword": "thread"})


def test_llm_error_ends_loop_and_logs():
    fresh_db(script=[QA, llm_client.LLMError("timeout")])
    res = agent.run_agent("프로세스 글")
    assert res["stop_reason"] == "llm_error" and res["answer"].startswith("LLM 호출이 실패해")
    assert database.agent_log(res["trace_id"])["stop_reason"] == "llm_error"


def test_log_saved_even_when_run_crashes():
    fresh_db(script=[QA])  # 루프 첫 호출에서 대본이 바닥난다
    try:
        agent.run_agent("프로세스 글")
    except ScriptExhausted:
        pass
    else:
        raise AssertionError("ScriptExhausted가 새어 나오지 않았다")
    with database.connect() as conn:
        row = conn.execute("SELECT stop_reason FROM agent_logs ORDER BY id DESC LIMIT 1").fetchone()
    assert row[0] == "internal_error"


def test_two_requests_in_one_step_checked_separately():
    fresh_db(script=[QA, tool_calls(("get_post", {"post_id": 1}), ("get_post", {"post_id": 1})), "답변"])
    res = agent.run_agent("1번 글")
    assert [s["kind"] for s in run_steps(res) if s["kind"] != "classify"] == ["model", "blocked"]


def test_moderation_agent_type_and_structured_result():
    fresh_db(script=['{"type": "moderation"}', tool_call("analyze_moderation", days=30), "#33 글에서 감정 격화가 감지되었습니다."])
    res = agent.run_agent("최근 논쟁이 심한 댓글이 있는지 봐줘")
    assert res["request_type"] == "moderation"
    assert "analyze_moderation" in res["used_tools"]
    assert res["structured_result"]["flagged_count"] >= 2
    assert len(res["references"]) >= 2
    assert res["steps"] and isinstance(res["duration_ms"], int)


def test_create_draft_mode_runs_create_post_draft():
    draft_json = '{"title": "TCP 핸드셰이크 질문", "body": "[배경]\\n네트워크 공부 중입니다.\\n[질문]\\n3-way handshake 이유가 궁금합니다.", "tags": ["네트워크", "TCP"], "checklist": ["기존 글 검색"]}'
    fresh_db(script=[tool_call("create_post_draft", topic="TCP 3-way handshake", style="question"), draft_json, "초안을 만들었습니다."])
    res = agent.run_agent("", mode="create_draft", draft={"title": "TCP 3-way handshake", "body": "왜 세 번인지 궁금"})
    assert res["request_type"] == "writing_assist" and "create_post_draft" in res["used_tools"]
    assert res["structured_result"]["title"] == "TCP 핸드셰이크 질문"
