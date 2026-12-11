def search_similar(query: str, top_k: int = 5, category_id: int | None = None) -> list[dict]:
    """질문 텍스트 → 유사한 글 [{post_id, title, snippet, score}]

    TODO(D2):
    1. embed([query]) → vector_store.query
    2. 같은 post_id 청크가 여러 개면 최고 점수 하나만 (중복 제거)
    3. 사용처: 글 작성 화면 "비슷한 질문" 추천, D3 Agent 의 검색 도구
    """
    raise NotImplementedError
