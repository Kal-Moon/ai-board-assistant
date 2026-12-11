"""MySQL → 벡터 DB 동기화"""


def index_post(post_id: int):
    """TODO(D2): post 조회 → 삭제됐으면 delete_by_post
                 아니면 build_document → split → embed → (기존 것 삭제 후) upsert
    post_service.create/update/delete, comment_service.create 에서 호출
    """
    raise NotImplementedError


def reindex_all():
    """TODO(D2): 전체 글 다시 인덱싱 (초기 데이터 넣을 때 / 벡터 DB 날렸을 때)
    python -m app.ai.rag.indexer 로 실행할 수 있게 __main__ 블록 추가 추천
    """
    raise NotImplementedError
