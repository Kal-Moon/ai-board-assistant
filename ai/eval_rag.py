"""RAG 정량 평가 하네스 (Recall@1, Recall@3, MRR, OOD 차단율 + 순수 벡터 vs RRF+Reranker 비교).

실행: python -m ai.eval_rag
"""
import json
import sys

from ai import rag

# 정글 게시판 시드 34개 기준 검증 평가셋 (정답 게시글 ID 매핑 + 무관 질문 OOD)
EVAL_CASES = [
    {"query": "프로세스와 스레드 차이를 설명한 글을 찾아줘", "expected": {1, 2, 3}},
    {"query": "문맥 교환 비용이 왜 큰가요?", "expected": {2}},
    {"query": "스레드끼리 스택 메모리도 공유하나요?", "expected": {3, 1}},
    {"query": "뮤텍스와 세마포어는 언제 각각 쓰나요?", "expected": {4}},
    {"query": "가상 메모리 페이지 폴트 처리 순서가 궁금합니다", "expected": {5}},
    {"query": "다익스트라에서 음수 간선이 안 되는 이유", "expected": {6}},
    {"query": "배낭 문제 DP 1차원 역순 순회 이유", "expected": {7}},
    {"query": "TCP 3-way handshake 왜 세 번 주고받나요?", "expected": {9}},
    {"query": "Git 충돌 해결 방법 정리", "expected": {12}},
    {"query": "코드 리뷰 PR 기준과 Nitpick Blocker", "expected": {33}},
]

OOD_CASES = [
    "프랑스 파리 맛집 추천 리스트가 있나요?",
    "고양이 예방접종 주기와 비용이 궁금합니다",
    "테니스 서브 스핀 잘 넣는 법 알려줘",
    "주식 배당금 세금 계산 방법",
]


def evaluate_mode(hybrid=True, rerank=True, cases=None, ood_cases=None):
    """주어진 검색 모드에 대해 Recall@1, Recall@3, MRR, OOD 차단율을 계산한다."""
    cases = cases if cases is not None else EVAL_CASES
    ood_cases = ood_cases if ood_cases is not None else OOD_CASES
    r1 = r3 = 0
    rr_sum = 0.0
    details = []

    for c in cases:
        res = rag.search(c["query"], hybrid=hybrid, rerank=rerank)
        ids = [r["post_id"] for r in res]
        hit_rank = next((idx + 1 for idx, pid in enumerate(ids) if pid in c["expected"]), None)
        if hit_rank == 1:
            r1 += 1
        if hit_rank is not None and hit_rank <= 3:
            r3 += 1
        if hit_rank is not None:
            rr_sum += 1.0 / hit_rank
        details.append({
            "query": c["query"],
            "expected": sorted(c["expected"]),
            "returned": ids,
            "hit_rank": hit_rank,
            "top_score": res[0]["score"] if res else 0.0,
        })

    ood_blocked = 0
    for q in ood_cases:
        res = rag.search(q, hybrid=hybrid, rerank=rerank)
        if not rag.judge_evidence(res):
            ood_blocked += 1

    n = max(1, len(cases))
    n_ood = max(1, len(ood_cases))
    return {
        "mode": f"hybrid={hybrid}, rerank={rerank}",
        "recall_at_1": round(r1 / n, 4),
        "recall_at_3": round(r3 / n, 4),
        "mrr": round(rr_sum / n, 4),
        "ood_rejection_rate": round(ood_blocked / n_ood, 4),
        "total_cases": len(cases),
        "ood_cases": len(ood_cases),
        "details": details,
    }


def compare_modes():
    return {
        "vector_only": evaluate_mode(hybrid=False, rerank=False),
        "hybrid_rrf": evaluate_mode(hybrid=True, rerank=False),
        "hybrid_rrf_rerank": evaluate_mode(hybrid=True, rerank=True),
    }


if __name__ == "__main__":
    report = compare_modes()
    if "--json" in sys.argv:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{'Mode':22s} | {'Recall@1':>8s} | {'Recall@3':>8s} | {'MRR':>6s} | {'OOD차단':>8s}")
        print("-" * 64)
        for name, m in report.items():
            print(f"{name:22s} | {m['recall_at_1']*100:7.1f}% | {m['recall_at_3']*100:7.1f}% | {m['mrr']:6.3f} | {m['ood_rejection_rate']*100:7.1f}%")
