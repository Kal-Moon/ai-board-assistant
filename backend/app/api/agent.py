"""AI 에이전트 API (아직 create_app 에 등록 안 됨 → D3 에 등록)"""
from flask import Blueprint, request

bp = Blueprint("agent", __name__)


@bp.post("/posts/<int:post_id>/answer")
def generate_answer(post_id):
    """POST /api/agent/posts/<id>/answer
    TODO(D3): ai.agent.runner.answer_post(post_id) 호출
              → Agent 가 유사 글 검색(RAG) 후 답변 생성 → AI 댓글로 저장 → 댓글 반환
    """
    raise NotImplementedError


@bp.post("/chat")
def chat():
    """POST /api/agent/chat   body: {message, history?}
    TODO(D3, 선택): 게시판 내용을 근거로 답하는 챗봇. 여유 있으면 SSE 스트리밍
    """
    raise NotImplementedError
