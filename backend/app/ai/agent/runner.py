"""에이전트 루프: LLM 호출 → 도구 요청이 있으면 실행 → 결과를 다시 LLM 에 → 최종 답 나올 때까지 반복"""

MAX_STEPS = 6  # 무한 루프 방지


def run(user_message: str, history: list[dict] | None = None) -> dict:
    """TODO(D3):
    messages = history + [user]
    for step in range(MAX_STEPS):
        resp = llm.chat(messages, system=SYSTEM_PROMPT, tools=TOOLS)
        도구 호출 없으면 → return {"answer": ..., "sources": [참고한 post_id 들]}
        도구 호출 있으면 → run_tool 실행 → 결과를 messages 에 추가
    """
    raise NotImplementedError


def answer_post(post_id: int):
    """글 하나에 AI 답변 댓글 달기
    TODO(D3): 글 내용을 user_message 로 run() → comment_service.create_comment(author_name="AI 도우미", ...)
              답변 끝에 근거 글 링크(#post_id) 붙이기
    """
    raise NotImplementedError
