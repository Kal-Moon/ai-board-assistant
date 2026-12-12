"""API 6개 (설계 §6.2, §12.1). 가짜 LLM.

앞부분은 handle_* 일반 함수를 직접 부른다 (Flask 없이 돈다). test_flask_*는 Flask 테스트 클라이언트로 라우팅·413·404 JSON을 본다.
"""
import app as web
import config
from ai import llm_client, rag
from db import database
from tests.fake_llm import fresh_db, no_backend, tool_call

VALID_POST = {"title": "새 질문입니다", "body": "본문은 다섯 글자 이상", "author": "student99", "tags": ["운영체제", "새태그"]}


def expect_error(fn, *args, status, code, field=None):
    try:
        fn(*args)
    except web.ApiError as e:
        assert (e.status, e.code) == (status, code), (e.status, e.code, str(e))
        body = e.body()
        assert body["ok"] is False and body["message"]
        if field:
            assert body["field"] == field
        return body
    raise AssertionError(f"{fn.__name__}가 {status} {code}를 내지 않았다")


def test_list_posts_validation():
    fresh_db(index=False)
    status, body = web.handle_list_posts({"days": "7"})
    assert status == 200 and len(body["posts"]) == 12
    assert set(body["posts"][0]) == {"id", "title", "author", "tags", "created_at", "comment_count"}
    expect_error(web.handle_list_posts, {"days": "0"}, status=400, code="VALIDATION_ERROR", field="days")
    expect_error(web.handle_list_posts, {"limit": "abc"}, status=400, code="VALIDATION_ERROR", field="limit")
    for bad in ("²", "--5"):  # 예전 검사(isdigit, lstrip)는 통과시켜 int()에서 500이 나던 값
        expect_error(web.handle_list_posts, {"days": bad}, status=400, code="VALIDATION_ERROR", field="days")
    assert len(web.handle_list_posts({"tag": "알고리즘"})[1]["posts"]) == 9  # 알고리즘 주제 8개 + 스터디 회고 1개


def test_get_post_and_404():
    fresh_db(index=False)
    status, body = web.handle_get_post(3)
    assert status == 200 and body["id"] == 3 and len(body["comments"]) >= 4
    expect_error(web.handle_get_post, 9999, status=404, code="NOT_FOUND")


def test_create_post_validation_and_index_status():
    fresh_db(index=True)
    expect_error(web.handle_create_post, {**VALID_POST, "title": " "}, status=400, code="VALIDATION_ERROR", field="title")
    expect_error(web.handle_create_post, {**VALID_POST, "tags": list("abcdef")}, status=400, code="VALIDATION_ERROR", field="tags")
    expect_error(web.handle_create_post, None, status=400, code="VALIDATION_ERROR")
    status, body = web.handle_create_post(VALID_POST)
    assert status == 201 and body["index_status"] == "ok" and body["post"]["tags"] == ["운영체제", "새태그"]
    no_backend()  # 키가 없어도 글은 저장되고 index_status만 failed
    status, body = web.handle_create_post(VALID_POST)
    assert status == 201 and body["index_status"] == "failed" and database.get_post(body["post"]["id"])


def test_add_comment_reindexes():
    fresh_db(index=True)
    expect_error(web.handle_add_comment, 9999, {"author": "a", "body": "b"}, status=404, code="NOT_FOUND")
    expect_error(web.handle_add_comment, 1, {"author": "", "body": "b"}, status=400, code="VALIDATION_ERROR", field="author")
    before = database.chunk_stamp()
    status, body = web.handle_add_comment(1, {"author": "student50", "body": "스레드 스택 크기도 궁금합니다"})
    assert status == 201 and body["index_status"] == "ok" and body["comment"]["author"] == "student50"
    assert database.chunk_stamp() != before
    assert database.get_post(1)["comments"][-1]["body"] == "스레드 스택 크기도 궁금합니다"


def test_rag_ask_errors():
    fresh_db(index=True, script=["#1 글 참고"])
    status, body = web.handle_rag_ask({"question": "프로세스와 스레드 차이를 설명한 글을 찾아줘"})
    assert status == 200 and body["sufficient_evidence"] is True and body["references"][0]["post_id"] == 1
    expect_error(web.handle_rag_ask, {"question": "a"}, status=400, code="VALIDATION_ERROR", field="question")
    config.EVIDENCE_THRESHOLD = None
    expect_error(web.handle_rag_ask, {"question": "프로세스"}, status=503, code="NOT_CALIBRATED")
    fresh_db(index=True, script=[llm_client.LLMError("공급자 500")])
    expect_error(web.handle_rag_ask, {"question": "프로세스와 스레드 차이"}, status=502, code="LLM_ERROR")
    no_backend()
    expect_error(web.handle_rag_ask, {"question": "프로세스"}, status=503, code="LLM_NOT_CONFIGURED")


def test_agent_run_validation():
    fresh_db(index=True, script=['{"type": "board_qa"}', tool_call("get_post", post_id=1), "답변"])
    expect_error(web.handle_agent_run, {}, status=400, code="VALIDATION_ERROR", field="query")
    expect_error(web.handle_agent_run, {"mode": "delete_all"}, status=400, code="VALIDATION_ERROR", field="mode")
    expect_error(web.handle_agent_run, {"query": "질문입니다", "mode": ["draft_review"]}, status=400, code="VALIDATION_ERROR", field="mode")
    expect_error(web.handle_agent_run, {"mode": "thread_summary", "post_id": True}, status=400, code="VALIDATION_ERROR", field="post_id")
    status, body = web.handle_agent_run({"query": "1번 글 보여줘"})
    assert status == 200 and body["used_tools"] == ["get_post"]
    assert set(body) >= {"request_type", "answer", "references", "used_tools", "failures", "stop_reason", "warnings", "trace_id"}
    no_backend()
    expect_error(web.handle_agent_run, {"query": "1번 글 보여줘"}, status=503, code="LLM_NOT_CONFIGURED")


def test_rag_answer_is_what_api_returns():
    fresh_db(index=True)
    status, body = web.handle_rag_ask({"question": "양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘"})
    assert body == {"answer": rag.NO_EVIDENCE, "references": [], "sufficient_evidence": False}


# ---------- Flask 경로 (flask가 설치되어 있어야 돈다) ----------
def client():
    fresh_db(index=True)
    application = web.create_app()
    application.config["TESTING"] = True
    return application.test_client()


def test_flask_routes_and_error_shapes():
    c = client()
    for page in ("/", "/posts/3", "/posts/new", "/assistant", "/monitor"):
        assert c.get(page).status_code == 200, page
    r = c.get("/api/posts?days=7")
    assert r.status_code == 200 and len(r.get_json()["posts"]) == 12
    r = c.get("/api/posts?q=프로세스&semantic=1")
    assert r.status_code == 200 and r.get_json()["mode"] == "semantic" and len(r.get_json()["posts"]) >= 1
    r = c.get("/api/posts/1/related")
    assert r.status_code == 200 and r.get_json()["llm_calls"] == 0 and len(r.get_json()["related"]) >= 1
    r = c.get("/api/stats")
    assert r.status_code == 200 and len(r.get_json()["mcp_tools"]) == 7
    r = c.get("/api/mcp/tools")
    assert r.status_code == 200 and len(r.get_json()["tools"]) == 7
    r = c.post("/api/mcp/call", json={"tool": "get_post", "arguments": {"post_id": 0}})
    assert r.status_code == 200 and r.get_json()["error_code"] == "VALIDATION_ERROR"
    r = c.get("/api/logs")
    assert r.status_code == 200 and len(r.get_json()["tool_logs"]) >= 1
    r = c.get("/api/posts/9999")
    assert r.status_code == 404 and r.get_json() == {"ok": False, "error_code": "NOT_FOUND", "message": "9999번 게시글이 없습니다"}
    r = c.get("/api/nothing")
    assert r.status_code == 404 and r.get_json()["error_code"] == "NOT_FOUND"
    r = c.post("/api/posts", json={**VALID_POST, "title": ""})
    assert r.status_code == 400 and r.get_json()["field"] == "title"
    r = c.post("/api/posts", json=VALID_POST)
    assert r.status_code == 201 and r.get_json()["index_status"] == "ok"


def test_flask_payload_too_large():
    c = client()
    r = c.post("/api/posts", data="x" * (config.MAX_CONTENT_LENGTH + 1), content_type="application/json")
    assert r.status_code == 413 and r.get_json()["error_code"] == "PAYLOAD_TOO_LARGE"


def test_same_ip_delete_post_and_comment():
    c = client()
    ip_a = {"REMOTE_ADDR": "10.0.0.1"}
    ip_b = {"REMOTE_ADDR": "10.0.0.2"}

    # 시드 글(author_ip 빈 문자열)은 어떤 IP에서도 삭제 불가
    r_seed = c.delete("/api/posts/1", environ_base=ip_a)
    assert r_seed.status_code == 403 and r_seed.get_json()["error_code"] == "FORBIDDEN"

    # A가 작성한 글: A에게는 can_delete=True, B에게는 False, 원 IP는 노출 안 됨
    created = c.post("/api/posts", json=VALID_POST, environ_base=ip_a).get_json()["post"]
    pid = created["id"]
    assert created["can_delete"] is True and "author_ip" not in created
    view_b = c.get(f"/api/posts/{pid}", environ_base=ip_b).get_json()
    assert view_b["can_delete"] is False and "author_ip" not in view_b

    # B가 댓글 작성 → A는 삭제 불가(403), B는 삭제 성공(200) + RAG 재인덱싱
    cmt = c.post(f"/api/posts/{pid}/comments", json={"author": "b_user", "body": "B의 댓글입니다"}, environ_base=ip_b).get_json()["comment"]
    cid = cmt["id"]
    assert cmt["can_delete"] is True
    assert c.delete(f"/api/posts/{pid}/comments/{cid}", environ_base=ip_a).status_code == 403
    del_c = c.delete(f"/api/posts/{pid}/comments/{cid}", environ_base=ip_b)
    assert del_c.status_code == 200 and del_c.get_json()["index_status"] == "ok"
    assert c.delete(f"/api/posts/{pid}/comments/{cid}", environ_base=ip_b).status_code == 404

    # 게시글 삭제: B는 403, A는 200 + rag_chunks까지 CASCADE 삭제
    assert c.delete(f"/api/posts/{pid}", environ_base=ip_b).status_code == 403
    del_p = c.delete(f"/api/posts/{pid}", environ_base=ip_a)
    assert del_p.status_code == 200 and del_p.get_json()["deleted_post_id"] == pid
    assert c.get(f"/api/posts/{pid}", environ_base=ip_a).status_code == 404
    assert pid not in database.chunk_count_by_post()


def test_quick_rag_cache_and_board_summarize_api():
    fake = fresh_db(index=True, script=["[ID: 1] 프로세스와 스레드 답변", "운영체제와 알고리즘 질문이 많습니다."])
    status, first = web.handle_rag_quick({"question": "프로세스와 스레드 차이를 설명한 글을 찾아줘", "background_distill": False})
    assert status == 200 and first["cache_hit"] is False
    status, second = web.handle_rag_quick({"question": "프로세스와 스레드 차이를 설명한 글을 찾아줘", "background_distill": False})
    assert status == 200 and second["cache_hit"] is True and len(fake.calls) == 1

    status, cache_res = web.handle_rag_cache({})
    assert status == 200 and cache_res["stats"]["entries"] == 1 and cache_res["stats"]["hits"] == 1
    cid = cache_res["items"][0]["id"]
    status, del_res = web.handle_delete_rag_cache(cid)
    assert status == 200 and del_res["deleted_cache_id"] == cid
    assert database.qa_cache_stats()["entries"] == 0 and database.qa_cache_stats()["indexed_tokens"] == 0
    expect_error(web.handle_delete_rag_cache, cid, status=404, code="NOT_FOUND")

    status, s1 = web.handle_board_summarize({"tag": "운영체제"})
    assert status == 200 and s1["cache_hit"] is False and s1["post_count"] >= 4
    status, s2 = web.handle_board_summarize({"tag": "운영체제"})
    assert status == 200 and s2["cache_hit"] is True and len(fake.calls) == 2
