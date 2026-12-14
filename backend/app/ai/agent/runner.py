"""에이전트 루프: LLM 호출 → 도구 요청이 있으면 실행 → 결과를 다시 LLM 에 → 최종 답 나올 때까지 반복"""
from app.ai.llm import client as llm
from app.ai.agent.tools import TOOLS, run_tool
from app.services import post_service, comment_service
from app.utils.errors import ApiError
from pathlib import Path

import json
import secrets


SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")

MAX_STEPS = 6  


def run(user_message: str, history: list[dict] | None = None) -> dict:
    """
    messages = history + [user]
    for step in range(MAX_STEPS):
        resp = llm.chat(messages, system=SYSTEM_PROMPT, tools=TOOLS)
        도구 호출 없으면 → return {"answer": ..., "sources": [참고한 post_id 들]}
        도구 호출 있으면 → run_tool 실행 → 결과를 messages 에 추가
    """
    message = (history or []) + [{"role": "user", "content": user_message}]
    sources = set()
    last_message = "더 이상 도구를 쓸 수 없어. 지금까지 찾은 내용만으로 답해. 근거가 부족하면 부족하다고 밝혀"

    for step in range (MAX_STEPS):
        tools = TOOLS
        if step == MAX_STEPS-1:
            message.append({"role": "user", "content": last_message})
            tools = None

        resp = llm.chat(messages=message, system=SYSTEM_PROMPT, tools=tools)
        if not resp["tool_calls"]: 
            return {"answer": resp["text"], "sources": sorted(sources)}
        
        message.append({"role": "model", "tool_calls":resp["tool_calls"]})

        for call in resp["tool_calls"]:
            result = run_tool(call["name"], call["args"])
            if call["name"] == "get_post":
                data = json.loads(result)
                if "error" not in data:
                    sources.add(data["post_id"])
            message.append({"role": "tool", "name": call["name"], "result": result, "id": call["id"]})

    return{"answer": None, "sources": sorted(sources)}

    


def answer_post(post_id: int):
    """글 하나에 AI 답변 댓글 달기
    TODO(D3): 글 내용을 user_message 로 run() → comment_service.create_comment(author_name="AI 도우미", ...)
              답변 끝에 근거 글 링크(#post_id) 붙이기
    """
    post = post_service.get_post(post_id=post_id, increase_view=False)
    user_message = f"다음 게시글 질문에 답해줘.\n제목: {post.title}\n본문: {post.content}\n이 글(#{post_id})은 질문 자체이니 근거로 쓰지 마."
    result = run(user_message=user_message)

    if not result["answer"]:
        raise ApiError(503, "AI_NO_ANSWER", "답변을 만들지 못했어요. 잠시 후 다시 시도해주세요.")

    sources = [s for s in result["sources"] if s != post_id]
    content = result["answer"]
    if sources:
        content += "\n\n참고한 글: " + ", ".join(f"#{s}" for s in sources)

    return comment_service.create_comment(post_id=post_id, author_name="AI 도우미", password=secrets.token_urlsafe(16), content=content)


