"""에이전트 루프: LLM 호출 → 도구 요청이 있으면 실행 → 결과를 다시 LLM 에 → 최종 답 나올 때까지 반복"""
from app.ai.llm import client as llm
from app.ai.agent.tools import TOOLS, run_tool
from app.services import post_service, comment_service
from app.utils.errors import ApiError
from flask import current_app
from pathlib import Path

import json
import logging
import secrets

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")

MAX_STEPS = 6
MAX_CONTEXT_LEN = 1500  # 챗봇에 붙이는 "지금 보는 글" 본문 최대 글자 수 (길면 앞부분만)


def _select_tools():
    """이번 run() 에서 쓸 도구 묶음을 고른다 → (도구 목록, 실행 함수, 출처)

    정책:
    - USE_MCP 꺼짐                      → 로컬 (TOOLS / run_tool)
    - USE_MCP 켜짐 + list_tools 성공    → MCP (mcp_client)
    - USE_MCP 켜짐 + 실패(서버 꺼짐 등) → 경고 로그 + 로컬로 대체
    판단은 run() 시작 때 한 번만 → 한 답변 안에서 도구 출처가 섞이지 않음.
    그 뒤 개별 도구 실패는 대체하지 않고 오류 결과를 LLM 에 그대로 준다.
    """
    if not current_app.config.get("USE_MCP"):
        return TOOLS, run_tool, "local"

    try:
        # 여기서 import: mcp 패키지가 없는 환경에서도 USE_MCP=0 이면 서버가 뜨게
        from app.ai.mcp_client import client as mcp_client
        tools = mcp_client.list_tools()
    except Exception:
        logger.warning("MCP 서버에 연결하지 못해 로컬 도구로 대체합니다", exc_info=True)
        return TOOLS, run_tool, "local"

    return tools, mcp_client.call_tool, "mcp"


def run(user_message: str, history: list[dict] | None = None) -> dict:
    """
    messages = history + [user]
    for step in range(MAX_STEPS):
        resp = llm.chat(messages, system=SYSTEM_PROMPT, tools=TOOLS)
        도구 호출 없으면 → return {"answer": ..., "sources": [참고한 post_id 들], "source_posts": [...], ...}
        도구 호출 있으면 → run_tool 실행 → 결과를 messages 에 추가
    """
    message = (history or []) + [{"role": "user", "content": user_message}]
    sources = {}  # get_post 로 실제로 읽은 글: post_id → 제목 (제목은 챗봇 화면의 근거 링크에 씀)
    last_message = "더 이상 도구를 쓸 수 없어. 지금까지 찾은 내용만으로 답해. 근거가 부족하면 부족하다고 밝혀"
    available_tools, execute, tool_source = _select_tools()  # 로컬 or MCP (이번 실행 내내 고정)

    for step in range (MAX_STEPS):
        tools = available_tools
        if step == MAX_STEPS-1:
            message.append({"role": "user", "content": last_message})
            tools = None

        resp = llm.chat(messages=message, system=SYSTEM_PROMPT, tools=tools)
        if not resp["tool_calls"]:
            return _result(resp["text"], sources, tool_source)

        message.append({"role": "model", "tool_calls":resp["tool_calls"]})

        for call in resp["tool_calls"]:
            result = execute(call["name"], call["args"])  # 둘 다 같은 형식의 JSON 문자열을 돌려줌
            if call["name"] == "get_post":
                data = json.loads(result)
                if "error" not in data:
                    sources[data["post_id"]] = data.get("title", "")
            message.append({"role": "tool", "name": call["name"], "result": result, "id": call["id"]})

    return _result(None, sources, tool_source)


def _result(answer: str | None, sources: dict, tool_source: str) -> dict:
    """run() 이 돌려주는 모양 (return 하는 곳이 두 군데라 한 곳에서 만든다)
    - sources      : 근거로 읽은 글 번호 [1, 6]                 → answer_post 의 "참고한 글: #1, #6"
    - source_posts : 같은 글들의 번호 + 제목 [{post_id, title}] → 챗봇 화면의 근거 링크
    """
    ids = sorted(sources)
    return {
        "answer": answer,
        "sources": ids,
        "source_posts": [{"post_id": i, "title": sources[i]} for i in ids],
        "tool_source": tool_source,
    }

    


def with_post_context(user_message: str, post_id: int) -> str:
    """챗봇: 사용자가 지금 보고 있는 글을 질문 앞에 붙인다 → "이 글" 이 무슨 글인지 LLM 이 알 수 있게

    - 없거나 삭제된 글이면 post_service 가 404 를 던진다 (LLM 을 부르기 전에 끝남)
    - 조회수는 안 올림. 본문이 길면 앞부분만 (댓글·답변은 필요하면 LLM 이 get_post 로 읽음)
    - 대화 기록(history)에는 사용자가 친 원래 질문만 남는다 (프론트가 들고 있음)
    """
    post = post_service.get_post(post_id=post_id, increase_view=False)
    content = post.content
    if len(content) > MAX_CONTEXT_LEN:
        content = content[:MAX_CONTEXT_LEN] + "..."
    return (
        f"[사용자가 지금 보고 있는 글 #{post_id}]\n"
        f"제목: {post.title}\n"
        f"본문: {content}\n"
        f"(질문의 \"이 글\"은 위 글이다. 이 글에 달린 답변이 필요하면 get_post 로 읽어라)\n\n"
        f"[질문]\n{user_message}"
    )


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


