"""MySQL → 벡터 DB 동기화"""
from app.extensions import db
from app.models import Post
from app.ai.llm.client import embed
from app.ai.rag import chunker, vector_store

def index_post(post_id: int) -> int:
    """글 1개를 벡터 DB 에 MySQL 현재 상태대로 맞춘다 → 저장한 청크 개수 반환
    - 글이 없거나 삭제됨: 벡터 DB 에서 그 글 청크 삭제
    - 살아 있는 글: build_chunks → embed → (기존 것 삭제 후) upsert
    post_service.create/update/delete, comment_service.create 에서 호출 (앱 컨텍스트 필요)
    """
    # 1. 글 가져오기 (없으면 None)
    post = db.session.get(Post, post_id)

    # 2. 없거나 삭제된 글 → 검색에 안 나오게 지우고 끝
    if post is None or post.is_deleted:
        vector_store.delete_by_post(post_id=post_id)
        return 0

    # 3. 글 → 청크 [{id, text, metadata}, ...]
    chunks = chunker.build_chunks(post)

    # 4. 세로로 쪼개기: embed / upsert 는 항목별 리스트를 받음
    ids = [c["id"] for c in chunks]
    texts = [c["text"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]

    # 5. 텍스트 → 벡터 (저장용). API 호출이라 실패할 수 있음
    embeddings = embed(texts)

    # 6. 임베딩이 성공한 뒤에 예전 청크 삭제 (청크 개수가 줄었을 때 옛 청크가 남지 않게)
    vector_store.delete_by_post(post_id)

    # 7. 새 청크 저장
    vector_store.upsert(ids=ids, embeddings=embeddings, documents=texts, metadatas=metadatas)
    return len(ids)


def reindex_all() -> dict:
    """벡터 DB 를 비우고 살아 있는 글 전부 다시 인덱싱 (시드 넣은 뒤 / 청킹 설정 바꾼 뒤 / 벡터 DB 꼬였을 때)
    → {"posts": 처리한 글 수, "chunks": 저장한 청크 수, "failed": [실패한 post_id]}

    실행: backend 폴더에서  python -m app.ai.rag.indexer
    """
    # 1. 전부 비우기: MySQL 에서 이미 지워진 글의 청크나 예전 청킹 설정으로 만든 청크까지 정리
    vector_store.clear()

    # 2. 삭제 안 된 글만, 번호 순서대로
    post_ids = [pid for (pid,) in db.session.query(Post.post_id)
                .filter(Post.deleted_at.is_(None))
                .order_by(Post.post_id)]

    # 3. 글 하나씩 index_post. 하나가 실패해도(API 오류 등) 나머지는 계속
    total_chunks, failed = 0, []
    for pid in post_ids:
        try:
            total_chunks += index_post(pid)
        except Exception as e:  # noqa: BLE001  어떤 글이 왜 실패했는지 보여주고 넘어감
            failed.append(pid)
            print(f"  [실패] post {pid}: {e}")

    return {"posts": len(post_ids) - len(failed), "chunks": total_chunks, "failed": failed}


if __name__ == "__main__":
    # 터미널 실행은 Flask 요청 밖이라 앱 컨텍스트를 직접 열어야 db.session 을 쓸 수 있음
    from app import create_app

    with create_app().app_context():
        result = reindex_all()
    print(f"인덱싱 완료: 글 {result['posts']}개 → 청크 {result['chunks']}개")
    if result["failed"]:
        print(f"실패한 글: {result['failed']}  (다시 실행하면 재시도)")
