"""AI 에이전트 API (아직 create_app 에 등록 안 됨 → D3 에 등록)"""
from flask import Blueprint, request
from app.serializers import comment_to_dict
from app.ai.agent.runner import answer_post
from app.utils.errors import ApiError, bad_request
from app.ai.agent.runner import run

bp = Blueprint("agent", __name__)


@bp.post("/posts/<int:post_id>/answer")
def generate_answer(post_id):
    """POST /api/agent/posts/<id>/answer
    TODO(D3): ai.agent.runner.answer_post(post_id) 호출
              → Agent 가 유사 글 검색(RAG) 후 답변 생성 → AI 댓글로 저장 → 댓글 반환
    """

    comment = answer_post(post_id=post_id)
    return comment_to_dict(comment), 201


@bp.post("/chat")
def chat():
    """POST /api/agent/chat   body: {message, history?}
    TODO(D3, 선택): 게시판 내용을 근거로 답하는 챗봇. 여유 있으면 SSE 스트리밍
    """
    data = request.get_json(silent=True) or {}

    message = data.get("message")
    history = data.get("history") or []
    if not isinstance(message, str) or not message.strip():
        raise bad_request("message는 필수입니다.")
    if not isinstance(history, list):
        raise bad_request("history는 [{role, content}, ...] 형식의 리스트여야 합니다.")
    history = [{"role": h["role"], "content" : h["content"]}for h in history
    if isinstance(h, dict) and h.get("role") in ("user", "model") and isinstance(h.get("content"), str)]
    
    result = run(message, history)
    if not result["answer"]:
        raise ApiError(503, "AI_NO_ANSWER", "답변을 만들지 못했어요. 잠시 후 다시 시도해주세요.")
    return result
