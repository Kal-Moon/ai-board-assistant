"""보안 취약점·경계 버그·미검증 경로 통합 회귀 테스트. 네트워크 호출 없음."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import app as web
import config
from ai import agent, llm_client, rag
from db import database
from tests.fake_llm import fresh_db


VALID_POST = {"title": "보안 테스트 글", "body": "본문은 다섯 글자 이상입니다.", "author": "sec_user", "tags": ["운영체제"]}


def _client(script=None):
    fresh_db(index=True, script=script)
    application = web.create_app()
    application.config["TESTING"] = True
    return application.test_client()


def test_xff_spoofing_blocked_by_default_and_allowed_when_trust_proxy():
    saved = config.TRUST_PROXY
    try:
        config.TRUST_PROXY = False
        c = _client()
        created = c.post("/api/posts", json=VALID_POST, environ_base={"REMOTE_ADDR": "10.0.0.1"}).get_json()["post"]
        pid = created["id"]

        # 공격자(10.0.0.99)가 X-Forwarded-For: 10.0.0.1로 위조해도 기본값에서는 403 차단!
        spoof = c.delete(
            f"/api/posts/{pid}",
            headers={"X-Forwarded-For": "10.0.0.1"},
            environ_base={"REMOTE_ADDR": "10.0.0.99"},
        )
        assert spoof.status_code == 403 and spoof.get_json()["error_code"] == "FORBIDDEN"
        assert database.get_post(pid) is not None

        # 명시적으로 TRUST_PROXY=True(리버스 프록시 뒤)일 때만 X-Forwarded-For 신뢰
        config.TRUST_PROXY = True
        ok = c.delete(
            f"/api/posts/{pid}",
            headers={"X-Forwarded-For": "10.0.0.1"},
            environ_base={"REMOTE_ADDR": "127.0.0.1"},
        )
        assert ok.status_code == 200 and database.get_post(pid) is None
    finally:
        config.TRUST_PROXY = saved


def test_mcp_workbench_blocks_private_agent_only_tool():
    c = _client()
    r = c.post("/api/mcp/call", json={"tool": "rag_search", "arguments": {"query": "프로세스"}})
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is False and body["error_code"] == "TOOL_NOT_ALLOWED"
    logs = database.tool_logs("workbench")
    assert logs and logs[-1]["tool_name"] == "rag_search" and logs[-1]["error_code"] == "TOOL_NOT_ALLOWED"


def test_security_headers_present_on_pages_and_api():
    c = _client()
    for path in ("/", "/assistant", "/monitor", "/api/posts"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert r.headers.get("X-Content-Type-Options") == "nosniff"
        assert r.headers.get("X-Frame-Options") == "DENY"
        assert r.headers.get("Referrer-Policy") == "same-origin"
        csp = r.headers.get("Content-Security-Policy") or ""
        assert "default-src 'self'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp


class _TwoDimEmbed:
    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def chat(self, messages, tools=None, tool_choice="auto"):
        return {"text": "ok", "tool_calls": []}


def test_index_mismatch_returns_503_across_all_rag_endpoints():
    c = _client()
    # 512차원 인덱스가 들어 있는 상태에서 2차원 임베더로 교체
    llm_client.set_backend(_TwoDimEmbed())
    rag.clear_cache()

    for method, path, payload in [
        ("POST", "/api/rag/ask", {"question": "프로세스와 스레드 차이"}),
        ("POST", "/api/rag/quick", {"question": "프로세스와 스레드 차이", "use_cache": False}),
        ("GET", "/api/posts?q=프로세스&semantic=1", None),
    ]:
        r = c.post(path, json=payload) if method == "POST" else c.get(path)
        assert r.status_code == 503 and r.get_json()["error_code"] == "INDEX_MISMATCH", (path, r.status_code, r.get_json())


def test_openai_compat_rejects_non_http_url_schemes():
    for bad_url in ("file:///etc/passwd", "ftp://example.com/v1", "javascript:alert(1)"):
        try:
            llm_client.OpenAICompatBackend("openai_compat", bad_url, "k", "m", "e")
        except llm_client.LLMNotConfigured:
            continue
        raise AssertionError(f"허용되지 않은 URL 스킴이 통과했다: {bad_url}")


def test_query_embedding_lru_cache_is_thread_safe():
    fresh_db(index=True)
    queries = [f"프로세스 스레드 질문 {i % 15}" for i in range(60)]
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(rag._embed_query, queries))
    assert len(results) == 60 and all(v.shape[0] == 512 for v in results)


def test_rag_quick_validates_boolean_flags():
    c = _client()
    r1 = c.post("/api/rag/quick", json={"question": "프로세스 차이", "use_cache": "false"})
    assert r1.status_code == 400 and r1.get_json()["field"] == "use_cache"
    r2 = c.post("/api/rag/quick", json={"question": "프로세스 차이", "background_distill": 1})
    assert r2.status_code == 400 and r2.get_json()["field"] == "background_distill"


def test_board_summarize_rejects_malformed_json_and_allows_empty_body():
    c = _client(script=["운영체제와 알고리즘 글이 많습니다."])
    bad_r = c.post("/api/board/summarize", data="{깨진 json", content_type="application/json")
    assert bad_r.status_code == 400 and bad_r.get_json()["error_code"] == "VALIDATION_ERROR"
    ok_r = c.post("/api/board/summarize", data="", content_type="application/json")
    assert ok_r.status_code == 200 and ok_r.get_json()["post_count"] >= 1


def test_rag_reindex_endpoint_prewarms_and_handles_failure():
    c = _client()
    r = c.post("/api/rag/reindex")
    assert r.status_code == 200 and r.get_json()["failed"] == 0
    assert database.qa_cache_stats()["entries"] >= 34

    class _Broken:
        def embed(self, texts):
            raise llm_client.LLMError("embed down")

    llm_client.set_backend(_Broken())
    r2 = c.post("/api/rag/reindex")
    assert r2.status_code == 200 and r2.get_json()["failed"] >= 1


def test_xss_payload_stored_safely_and_no_unsafe_dom_sinks():
    js_src = (config.ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(", js_src)

    c = _client()
    xss = "<script>alert(1)</script><img src=x onerror=alert(2)>"
    r = c.post("/api/posts", json={"title": xss[:40], "body": xss, "author": "<b>a</b>", "tags": ["xss"]})
    assert r.status_code == 201
    pid = r.get_json()["post"]["id"]
    got = c.get(f"/api/posts/{pid}").get_json()
    assert got["body"] == xss and got["author"] == "<b>a</b>"


def test_prompt_injection_defenses_in_rag_and_agent_prompts():
    assert "절대 따르지 않는다" in rag.SYSTEM_RULES
    run = agent.AgentRun("질문")
    run.type, run.cfg = "board_qa", agent.AGENT_TYPES["board_qa"]
    assert "절대 따르지 않는다" in run.system_prompt()


def test_comment_mutation_selectively_invalidates_only_target_post_cache():
    c = _client(script=["[ID: 1] 스레드 답변입니다.", "요약1"])
    r1 = c.post("/api/rag/quick", json={"question": "프로세스와 스레드 차이를 설명한 글을 찾아줘", "background_distill": False})
    assert r1.status_code == 200 and r1.get_json()["cache_hit"] is False

    # #20번 글에 댓글을 달아도 #1을 참조하는 캐시는 무효화되지 않아야 한다
    cmt = c.post("/api/posts/20/comments", json={"author": "u", "body": "다른 글 댓글입니다"})
    assert cmt.status_code == 201
    r2 = c.post("/api/rag/quick", json={"question": "프로세스와 스레드 차이를 설명한 글을 찾아줘", "background_distill": False})
    assert r2.status_code == 200 and r2.get_json()["cache_hit"] is True

    # #1번 글에 댓글을 달면 #1 참조 캐시는 정확히 무효화된다
    cmt1 = c.post("/api/posts/1/comments", json={"author": "u", "body": "1번 글 보충 댓글"})
    assert cmt1.status_code == 201
    assert database.find_qa_cache_exact(rag.normalize_question("프로세스와 스레드 차이를 설명한 글을 찾아줘"), config.EMBED_MODEL) is None
