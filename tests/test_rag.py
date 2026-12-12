"""문서 변환, 분할, 검색, 판정 (설계 §8, §12.1). 가짜 임베딩."""
import config
from ai import llm_client, rag
from db import database
from tests.fake_llm import fresh_db


def test_build_document_labels():
    post = {"title": "T", "author": "a", "created_at": "2026-12-08T21:00:00+09:00", "tags": ["x", "y"], "body": "B", "comments": []}
    doc = rag.build_document(post)
    assert doc.splitlines() == ["[제목] T", "[작성자] a | [작성일] 2026-12-08T21:00:00+09:00", "[태그] x, y", "[본문]", "B", "[댓글]", "(없음)"]


def test_split_1200_chars_without_sentence_end():
    text = "가" * 1200
    chunks = rag.split_chunks(text)
    assert [len(c) for c in chunks] == [500, 500, 400]
    assert chunks == [text[0:500], text[400:900], text[800:1200]]


def test_split_501_chars():
    text = "나" * 501
    assert rag.split_chunks(text) == [text[0:500], text[400:501]]


def test_split_pulls_end_back_to_sentence_end():
    text = "가" * 450 + ". " + "나" * 300  # 문장 끝이 [420, 500] 구간 안(452)에 있다
    chunks = rag.split_chunks(text)
    assert chunks[0].endswith(". ") and len(chunks[0]) == 452
    assert chunks[1] == text[352:]


def test_split_short_text_is_one_chunk():
    assert rag.split_chunks("짧은 글") == ["짧은 글"]


def test_split_rejects_overlap_not_smaller_than_size():
    try:
        rag.split_chunks("가" * 900, size=100, overlap=100)
    except AssertionError:
        return
    raise AssertionError("overlap >= size가 통과했다")


class FixedEmbed:
    """질문 벡터를 [1, 0]으로 고정한 가짜 (§8.5의 2차원 예)."""
    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]


def test_search_2d_example_order():
    fresh_db(index=False)
    llm_client.set_backend(FixedEmbed())
    database.replace_chunks(7, ["7-0", "7-1"], [[0.8, 0.6], [0.6, 0.8]], config.EMBED_MODEL)
    database.replace_chunks(12, ["12-0"], [[0.0, 1.0]], config.EMBED_MODEL)
    database.replace_chunks(3, ["3-0"], [[0.71, 0.71]], config.EMBED_MODEL)
    results = rag.search("아무 질문", top_k=3)
    assert [r["post_id"] for r in results] == [7, 3]
    assert [r["score"] for r in results] == [0.8, 0.71]
    assert results[0]["chunks"] == ["7-0", "7-1"]


def test_search_empty_index_returns_nothing_without_embedding():
    fake = fresh_db(index=False)
    assert rag.search("프로세스") == []
    assert fake.embed_calls == []
    assert rag.judge_evidence([]) is False


def test_search_dimension_mismatch():
    fresh_db(index=True)
    llm_client.set_backend(FixedEmbed())  # 2차원 질문 벡터 vs 512차원 인덱스
    try:
        rag.search("프로세스")
    except rag.IndexMismatch:
        return
    raise AssertionError("차원이 다른데 검색이 통과했다")


def test_answer_without_evidence_skips_chat():
    fake = fresh_db(index=True)
    out = rag.answer("양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘")
    assert out == {"answer": rag.NO_EVIDENCE, "references": [], "sufficient_evidence": False}
    assert fake.calls == []


def test_answer_with_evidence_calls_chat_once_without_tools():
    fake = fresh_db(index=True, script=["#1 글에 따르면 ..."])
    out = rag.answer("프로세스와 스레드 차이를 설명한 글을 찾아줘")
    assert out["sufficient_evidence"] is True
    assert len(out["references"]) >= 2
    assert {r["post_id"] for r in out["references"]} <= {1, 2, 3}  # seed의 프로세스·스레드 글
    assert len(fake.calls) == 1 and fake.calls[0]["tools"] == []
    assert "[ID: 1]" in fake.calls[0]["messages"][1]["content"]


def test_judge_evidence_requires_calibration():
    fresh_db(index=False)
    config.EVIDENCE_THRESHOLD = None
    try:
        rag.judge_evidence([{"score": 0.9}])
    except rag.NotCalibrated:
        return
    raise AssertionError("임계값 없이 판정했다")


class BrokenEmbed:
    def embed(self, texts):
        raise llm_client.LLMError("공급자 오류")


def test_index_failure_keeps_old_chunks():
    fresh_db(index=True)
    before = database.chunk_count_by_post()[11]
    llm_client.set_backend(BrokenEmbed())
    assert rag.index_post(11) == "failed"
    assert database.chunk_count_by_post()[11] == before


def test_long_post_gets_several_chunks_and_comment_reindex():
    fresh_db(index=True)
    counts = database.chunk_count_by_post()
    assert max(counts.values()) >= 2  # 긴 글이 분할된다
    pid = database.create_post("짧은 글 하나", "가" * 400, "t", [])  # 문서 전체가 500자 아래
    assert rag.index_post(pid) == "ok" and database.chunk_count_by_post()[pid] == 1
    database.add_comment(pid, "u", "나" * 120)  # 문서가 500자를 넘는다
    assert rag.index_post(pid) == "ok" and database.chunk_count_by_post()[pid] == 2


def test_check_index_counts_posts_without_chunks():
    fresh_db(index=True)
    assert rag.check_index() == 0
    database.replace_chunks(5, [], [], config.EMBED_MODEL)
    assert rag.check_index() == 1


def test_cache_does_not_leak_between_databases():
    fresh_db(index=True)
    first = rag.search("다익스트라 음수 간선")[0]["post_id"]
    fresh_db(index=False)  # 같은 seed, 인덱스 없음: 캐시가 남아 있으면 앞 DB의 결과가 나온다
    assert rag.search("다익스트라 음수 간선") == []
    assert first == 6


def test_query_embedding_cache_and_zero_llm_related_posts():
    fake = fresh_db(index=True)
    r1 = rag.search("프로세스와 스레드 차이")
    r2 = rag.search("프로세스와 스레드 차이")
    assert r1 == r2 and len(fake.embed_calls) == 1  # 두 번째 동일 질문은 임베딩 캐시 적중
    fake.embed_calls.clear()
    rel = rag.related_posts(1, top_k=3)
    assert len(rel) == 3 and all(item["post_id"] != 1 for item in rel)
    assert fake.embed_calls == [] and fake.calls == []  # 유사글 추천은 LLM 호출 0회


def test_hybrid_search_returns_lexical_and_vector_breakdown():
    fresh_db(index=True)
    hits = rag.search("TCP 3-way handshake")
    assert hits and hits[0]["lexical_score"] > 0 and hits[0]["hybrid_score"] >= hits[0]["score"]


def test_semantic_qa_cache_hit_and_selective_invalidation():
    fake = fresh_db(index=True, script=["[ID: 1] 스레드는 코드·데이터·힙을 공유하고 스택은 따로 가집니다.", "갱신 후 새 답변"])
    first = rag.quick_answer("프로세스와 스레드 차이를 설명한 글을 찾아줘", background_distill=False)
    assert first["cache_hit"] is False and first["sufficient_evidence"] is True
    assert "프로세스" in first["question_tokens"] and len(fake.calls) == 1

    # 1) 완전 일치: Stage 0 exact_0api → 임베딩/채팅 외부 API 호출 0회!
    fake.embed_calls.clear()
    second = rag.quick_answer("프로세스와 스레드 차이를 설명한 글을 찾아줘", background_distill=False)
    assert second["cache_hit"] is True and second["match_mode"] == "exact_0api" and second["hit_count"] == 1
    assert fake.embed_calls == [] and len(fake.calls) == 1

    # 2) 다른 무관한 글(예: #20)이 수정/삭제돼도 #1 참조 캐시는 살아 있음 (선택 무효화!)
    database.invalidate_qa_cache_for_post(20)
    still_cached = rag.quick_answer("프로세스와 스레드 차이를 설명한 글을 찾아줘", background_distill=False)
    assert still_cached["cache_hit"] is True and len(fake.calls) == 1

    # 3) 실제로 참조된 #1 글이 갱신되면 그 캐시만 정확히 무효화됨
    database.invalidate_qa_cache_for_post(1)
    third = rag.quick_answer("프로세스와 스레드 차이를 설명한 글을 찾아줘", background_distill=False)
    assert third["cache_hit"] is False and len(fake.calls) == 2


def test_korean_particle_tokenizer_and_zero_api_prewarm():
    fake = fresh_db(index=True)
    # 한국어 조사 분리 확인 ("다익스트라에서" → "다익스트라")
    assert "다익스트라" in rag._tokenize("다익스트라에서 음수 간선이 안 되는 이유")
    # 0-API 전체 글 사전 토큰화·캐시 구축
    fake.embed_calls.clear()
    res = rag.prewarm_all_posts_qa()
    assert res["prewarmed_posts"] >= 34 and res["indexed_tokens"] > 100
    assert fake.embed_calls == [] and fake.calls == []
    # 사전 적재된 글 제목과 같은 질문은 외부 API 0회로 즉시 적중!
    hit = rag.quick_answer("다익스트라에서 음수 간선이 있으면 왜 안 되나요?", background_distill=False)
    assert hit["cache_hit"] is True and hit["match_mode"] == "exact_0api"
    assert fake.embed_calls == [] and fake.calls == []


def test_comment_noise_and_toxicity_filtering_for_rag():
    post = {
        "title": "코드 리뷰 질문",
        "author": "u1",
        "created_at": "2026-12-12T10:00:00+09:00",
        "tags": ["협업"],
        "body": "PR 승인 기준이 궁금합니다.",
        "comments": [
            {"author": "a", "body": "ㅋㅋㅋ"},
            {"author": "b", "body": "감사합니다!"},
            {"author": "c", "body": "기본도 안 된 코드는 리뷰할 가치도 없어요."},
            {"author": "d", "body": "Nitpick(선택 수정)과 Blocker(필수 수정) 라벨로 기준을 나누면 좋습니다."},
        ],
    }
    doc = rag.build_document(post)
    assert "ㅋㅋㅋ" not in doc
    assert "감사합니다!" not in doc
    assert "가치도 없어요" not in doc
    assert "Nitpick(선택 수정)" in doc
    assert "걸러내고" in rag.SYSTEM_RULES


def test_rrf_parent_child_reranker_and_eval_harness():
    from ai import eval_rag

    fake = fresh_db(index=True, script=['{"scores": {"6": 10, "7": 2, "1": 1}}'])
    # 1) RRF + 경량 Cross-Feature Reranker
    hits = rag.search("다익스트라 음수 간선", hybrid=True, rerank=True)
    assert hits and hits[0]["post_id"] == 6
    assert hits[0]["rrf_score"] > 0 and hits[0]["rerank_score"] >= hits[0]["score"]

    # 2) Parent-Child(Small-to-Big): 매칭 청크가 짧아도 부모 글 전체(댓글 포함)로 확장
    narrow_results = [{"post_id": 1, "title": "프로세스와 스레드는 무엇이 다른가요?", "chunks": ["짧은 일부 청크"]}]
    expanded = rag.reference_block(narrow_results, expand_parent=True)
    assert "스택과 레지스터" in expanded  # 부모 글의 댓글 내용까지 자동 포함

    # 3) LLM Reranker 모드 검증
    llm_reranked = rag.rerank_results("다익스트라 음수 간선", list(hits), use_llm=True)
    assert llm_reranked[0]["post_id"] == 6 and llm_reranked[0]["rerank_score"] == 1.0
    assert len(fake.calls) == 1

    # 4) 정량 평가 하네스(Recall@1, Recall@3, MRR, OOD) 동작 확인
    report = eval_rag.evaluate_mode(
        hybrid=True, rerank=True,
        cases=[{"query": "다익스트라에서 음수 간선이 안 되는 이유", "expected": {6}}],
        ood_cases=["양자 컴퓨터 큐비트 에러 정정 알고리즘"],
    )
    assert report["recall_at_1"] == 1.0 and report["mrr"] == 1.0 and report["ood_rejection_rate"] == 1.0
