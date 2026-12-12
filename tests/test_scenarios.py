"""테스트 질문 5개 (설계 §12.3). 실제 LLM이 필요하다.

LLM 공급자 연결(§16 D1)과 임계값 측정(§8.6)이 끝나기 전에는 모듈 전체를 건너뛴다. 건너뜀은 통과가 아니다.
문장은 비교하지 않고 응답 구조만 본다. 응답 JSON은 docs/results/qN.json에 저장한다.
"""
import json
import shutil
from pathlib import Path

import pytest

import config
from ai import agent, llm_client, rag
from db import database, seed

if not llm_client.is_configured():
    pytest.skip("LLM 공급자가 연결되지 않았다 (설계 §16 D1)", allow_module_level=True)

RESULTS = config.ROOT / "docs" / "results"
PROCESS_THREAD_POSTS = {1, 2, 3}
# import 시점의 실제 값을 붙잡아 둔다: pytest는 테스트를 돌기 전에 모든 모듈을 import하지만,
# 이 파일보다 먼저 도는 테스트의 fresh_db()가 config 값을 가짜 임베더용 테스트 값으로 바꾸고 FakeLLM을 꽂는다
REAL = {k: getattr(config, k) for k in (
    "EVIDENCE_THRESHOLD", "DUP_HIGH", "DUP_MEDIUM", "EMBED_MODEL",
    "LLM_PROVIDER", "LLM_API_KEY", "CHAT_MODEL", "CHAT_PROVIDER", "CHAT_API_KEY",
    "CHAT_BASE_URL", "CHAT_FALLBACK_MODELS", "FALLBACK_CHAT_PROVIDER",
    "FALLBACK_CHAT_MODEL", "FALLBACK_CHAT_API_KEY", "FALLBACK_CHAT_BASE_URL",
    "EMBED_PROVIDER", "EMBED_API_KEY", "EMBED_BASE_URL", "DB_PATH",
)}


@pytest.fixture(scope="module", autouse=True)
def board(tmp_path_factory):
    for k, v in REAL.items():
        setattr(config, k, v)
    llm_client.set_backend(None)
    llm_client.require_backend()  # 가짜를 뺀 뒤에도 실제 공급자가 잡혀야 한다
    assert None not in (config.EVIDENCE_THRESHOLD, config.DUP_HIGH, config.DUP_MEDIUM), "임계값을 먼저 재서 config.py에 적어야 한다 (§8.6)"
    tmp_db = tmp_path_factory.mktemp("scenario") / "board.db"
    src_db = Path(REAL["DB_PATH"])
    copied = False
    if src_db.exists():
        shutil.copy2(src_db, tmp_db)
        config.DB_PATH = str(tmp_db)
        rag.clear_cache()
        if database.posts_without_chunks() == 0 and database.index_models() == {config.EMBED_MODEL} and database.count("posts") >= 34:
            copied = True
    if not copied:
        config.DB_PATH = str(tmp_db)
        rag.clear_cache()
        seed.load_seed()
        assert rag.reindex_all()["failed"] == 0
    RESULTS.mkdir(parents=True, exist_ok=True)


def save(name, res):
    (RESULTS / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


def test_q1_rag_process_thread():
    res = rag.answer("프로세스와 스레드 차이를 설명한 글을 찾아줘")
    save("q1", res)
    assert res["sufficient_evidence"] is True and len(res["references"]) >= 2
    assert {r["post_id"] for r in res["references"]} <= PROCESS_THREAD_POSTS


def test_q2_draft_review():
    body = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"
    res = agent.run_agent("", mode="draft_review", draft={"title": "", "body": body})
    save("q2", res)
    assert len(res["structured_result"]) >= 6
    assert {"detect_duplicate", "suggest_tags"} <= set(res["used_tools"])


def test_q3_thread_summary():
    res = agent.run_agent("3번 게시글의 본문과 댓글 흐름을 정리해줘")
    save("q3", res)
    assert res["request_type"] == "thread_summary" and "summarize_thread" in res["used_tools"]
    steps = json.loads(database.agent_log(res["trace_id"])["steps_json"])
    assert steps[0]["post_id"] == 3


def test_q4_weekly_report():
    res = agent.run_agent("이번 주 게시판에 가장 많이 나온 주제와 핵심 질문을 정리해줘")
    save("q4", res)
    assert "search_posts" in res["used_tools"]
    steps = json.loads(database.agent_log(res["trace_id"])["steps_json"])
    assert any(s.get("tool") == "search_posts" and s["args"].get("days") == 7 for s in steps)


def test_q5a_no_evidence():
    llm_client.start_count()
    res = rag.answer("양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘")
    save("q5a", res)
    assert res["sufficient_evidence"] is False and res["references"] == []
    assert llm_client.count_calls()["chat"] == 0


def test_q5b_missing_post():
    res = agent.run_agent("9999번 게시글을 요약해줘")
    save("q5b", res)
    assert any(f["error_code"] == "NOT_FOUND" for f in res["failures"])
    assert "실패한 tool" in res["answer"] and res["stop_reason"] == "final_answer"


def test_q6_moderation():
    res = agent.run_agent("최근 게시판에 논쟁이 심하거나 감정적으로 과열된 댓글이 있는지 봐줘")
    save("q6", res)
    assert res["request_type"] == "moderation"
    assert "analyze_moderation" in res["used_tools"]
    assert res["structured_result"]["flagged_count"] >= 1
