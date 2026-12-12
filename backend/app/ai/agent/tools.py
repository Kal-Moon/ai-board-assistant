"""에이전트가 쓸 도구 정의 = services / retriever 를 감싼 얇은 함수들

TODO(D3): 각 도구를 (이름, 설명, 입력 JSON 스키마, 실행 함수) 로 정의
- search_posts(query, tag?)           → retriever.search_similar
- get_post(post_id)                   → post_service.get_post(increase_view=False) + 댓글
- list_tags()                         → tag_service.list_popular_tags
설명(description)을 구체적으로 써야 LLM 이 도구를 잘 고른다.
"""

TOOLS: list[dict] = []  # TODO(D3)


def run_tool(name: str, args: dict) -> str:
    """TODO(D3): 이름으로 도구 찾아 실행 → 결과를 문자열(JSON)로 반환"""
    raise NotImplementedError
