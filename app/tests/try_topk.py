"""k(LLM에 넘길 게시글 수)와 기준 점수를 바꿔 가며 검색 성능을 비교한다. 실제 DB가 아니라 임시 DB에 seed 데이터를 넣어 쓴다.

TF-IDF 검색만 비교 (무료, API 호출 없음): python app/tests/try_topk.py
의미 임베딩 검색 비교 + 세 방식(TF-IDF, 의미 임베딩, 하이브리드) 비교 (임베딩 API 사용): python app/tests/try_topk.py --embedding
답변까지 비교 (Gemini를 k마다 1번 호출): python app/tests/try_topk.py "문맥 교환이 왜 느린가요?"
"""
import os
import sys
import tempfile

OFFLINE, EMBEDDING = len(sys.argv) == 1, sys.argv[1:] == ["--embedding"]
if OFFLINE:
    os.environ["GEMINI_API_KEY"] = ""  # 키가 없으면 TF-IDF로 검색한다
os.environ["BOARD_DB"] = os.path.join(tempfile.mkdtemp(), "topk.db")  # 임베딩 캐시용 임시 DB
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import rag  # noqa: E402
import seed  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")  # Windows에서 한글 출력이 깨지지 않게

# ---- 여기를 바꿔 가며 실험 ----
KS = [1, 3, 5, 10, 20]
# 첫 번째가 지금 앱의 값, 0은 거르지 않음 (두 방식은 점수 단위가 다르다)
MIN_SCORES = [rag.LIMITS["embedding"]["min"], 0.70, 0.62, 0] if EMBEDDING else [rag.LIMITS["tfidf"]["min"], 0.12, 0.08, 0]
# (질문, 정답 게시글 번호들). 글 제목을 그대로 베끼면 너무 쉬워지므로 다른 말로 쓴다.
CASES = [
    ("스레드끼리 메모리를 어디까지 같이 쓰나요?", {1}),
    ("스레드 전환이 프로세스 전환보다 싼 이유", {2, 29}),
    ("가끔만 실패하는 동시성 버그 잡는 법", {3}),
    ("락에 소유권이 있다는 게 무슨 뜻이에요?", {4}),
    ("필요할 때만 페이지를 메모리에 올리는 방식", {5}),
    ("연결할 때 패킷을 세 번 주고받는 이유", {6}),
    ("접속자가 많을 때 스레드 말고 쓸 수 있는 방법", {8}),
    ("도메인 이름이 IP로 바뀌는 과정", {9}),
    ("최단 경로 알고리즘 추천", {10, 12}),
    ("동적 계획법 문제 접근법", {11}),
    ("문서를 얼마나 크게 잘라야 하나요?", {14}),
    ("유료 임베딩 모델을 안 쓰고 검색하기", {15}),
    ("에이전트가 같은 도구만 반복해서 불러요", {17}),
    ("답변에 근거 글 번호를 항상 달게 하려면", {18}),
    ("모델이 준 JSON을 읽다가 에러가 나요", {19}),
    ("메모리 할당기 과제 점수 올린 경험", {20}),
    ("리뷰 코멘트를 부드럽게 쓰는 표현", {24}),
    ("브랜치 합칠 때 어떤 방식이 좋아요?", {25}),
    ("다른 포트에서 보낸 요청이 막혀요", {26}),
    ("과제용 데이터베이스 추천", {28}),
]
# 게시판에 답이 없는 질문. 글이 하나라도 통과하면 "근거 부족"이라고 답하지 못한다.
NO_ANSWER = ["쿠버네티스 배포 방법 알려줘", "리액트 상태 관리 라이브러리 추천", "도커 이미지 용량 줄이기",
             "자바 가비지 컬렉션 동작 원리", "정글 근처 점심 맛집", "토익 공부 방법"]
# -------------------------------


def load_index():
    return seed.seed(), len(rag.index().chunks)


def passed(q, k, min_score):
    """rag.ask()와 똑같이 기준 점수 미만은 버린다."""
    hits = rag.search_posts(q, k)
    assert not EMBEDDING or hits[0]["mode"] == "embedding", "임베딩 API를 쓸 수 없습니다. 잠시 뒤 다시 실행하세요."
    return {h["post_id"] for h in hits if h["score"] >= min_score}


def measure(k, min_score):
    recall = precision = count = 0
    for q, answer in CASES:
        got = passed(q, k, min_score)
        recall += len(got & answer) / len(answer)
        precision += len(got & answer) / len(got) if got else 0
        count += len(got)
    n = len(CASES)
    return recall / n, precision / n, count / n


def ranking(scores):
    """chunk 점수 -> 글 번호를 점수 높은 순으로 (글 점수 = 가장 높은 chunk 점수). 0점은 못 찾은 것."""
    best = {}
    for (pid, _, _), s in zip(rag.index().chunks, scores):
        best[pid] = max(best.get(pid, 0), float(s))
    return sorted((p for p in best if best[p] > 0), key=lambda p: -best[p])


def fuse(*rankings):
    """하이브리드: 점수 단위가 달라서 등수만으로 합친다 (RRF). 등수만 쓰므로 1등이 동점일 수 있다."""
    total = {}
    for r in rankings:
        for i, pid in enumerate(r, 1):
            total[pid] = total.get(pid, 0) + 1 / (60 + i)
    order = sorted(total, key=lambda p: -total[p])
    return order, {p for p in order if total[p] == total[order[0]]}


def compare_methods():
    idx = rag.index()
    first, tied, found = {}, {}, {}
    for q, answer in CASES:
        word, meaning = ranking(idx.word_scores(q)), ranking(idx.spread(idx.dense() @ rag.embed_query(q)))
        mixed, top = fuse(word, meaning)
        for name, r, best in (("TF-IDF", word, {word[0]}), ("의미 임베딩", meaning, {meaning[0]}), ("하이브리드", mixed, top)):
            first[name] = first.get(name, 0) + (best <= answer)
            tied[name] = tied.get(name, 0) + (bool(best & answer) and not best <= answer)
            found[name] = found.get(name, 0) + len(set(r[:5]) & answer) / len(answer) / len(CASES)
    print("\n[세 방식 비교, 기준 점수 없이]  1등이 정답 | 상위 5개로 찾은 정답")
    for name in first:
        tie = f" (오답과 공동 1등 {tied[name]}개 더)" if tied[name] else ""
        print(f"  {name}: {first[name]} / {len(CASES)}{tie} | {found[name]:.0%}")


def main():
    n_posts, n_chunks = load_index()
    if not OFFLINE and not EMBEDDING:
        for k in KS:
            r = rag.ask(sys.argv[1], k)
            print(f"\n===== k={k} | LLM에 넘긴 글: {[s['id'] for s in r['sources']]}\n{r['answer']}")
        return
    print(f"게시글 {n_posts}개, 청크 {n_chunks}개, 질문 {len(CASES)}개")
    for m in MIN_SCORES:
        wrong = sum(bool(passed(q, 1, m)) for q in NO_ANSWER)
        print(f"\n[기준 점수 {m}]  답이 없는 질문 {len(NO_ANSWER)}개 중 {wrong}개가 잘못 통과")
        print("  k | 정답을 찾은 비율 | 넘긴 글 중 정답 비율 | 넘긴 글 수(평균)")
        prev = 0
        for k in KS:
            recall, precision, count = measure(k, m)
            print(f"{k:3} | {recall:15.0%} | {precision:20.0%} | {count:8.1f}")
            assert recall >= prev, "k를 늘렸는데 찾은 정답이 줄면 계산이 잘못된 것"
            prev = recall
    if EMBEDDING:
        compare_methods()


if __name__ == "__main__":
    main()
