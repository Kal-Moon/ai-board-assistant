"""글/댓글이 바뀐 직후 벡터 DB 를 같이 갱신하는 연결 고리

서비스 함수가 commit 한 다음 sync_post(post_id) 를 부른다.
- 인덱싱이 실패해도(API 키 없음, 네트워크 오류 등) 예외를 밖으로 던지지 않는다.
  → MySQL 저장은 이미 끝났으니 글쓰기 자체는 성공시키고, 로그만 남긴다.
  → 놓친 글은 나중에 python -m app.ai.rag.indexer (reindex_all) 로 복구.
- indexer 는 함수 안에서 import 한다.
  import 시점에 genai.Client() / chromadb 가 초기화되므로, 맨 위에서 import 하면
  API 키가 없는 팀원은 게시판 서버 자체가 안 뜬다.
- AUTO_INDEX = False 로 끄면 아무것도 안 한다 (시드처럼 한꺼번에 넣고 reindex_all 할 때).
"""
from flask import current_app

AUTO_INDEX = True


def sync_post(post_id: int) -> None:
    if not AUTO_INDEX:
        return
    try:
        from app.ai.rag.indexer import index_post
        index_post(post_id)
    except Exception:
        current_app.logger.exception("벡터 DB 인덱싱 실패 (post_id=%s) → reindex_all 로 복구 가능", post_id)
