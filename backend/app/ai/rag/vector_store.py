"""벡터 DB 접근은 이 파일에서만. (MySQL 은 정본 데이터, 벡터 DB 는 검색용 사본)
- 각 청크 id: chunker.build_chunks 가 만든 id 그대로 (post-{post_id}-q0, post-{post_id}-a0 ...)
- delete_by_post 는 id 대신 where={"post_id": post_id} 로 지우면 청크 개수가 바뀌어도 안전
- metadata: {"post_id": ..., "tags": ["운영체제", "스레드"] (리스트, where={"tags": {"$contains": 태그}} 로 필터), "has_accepted": ...}
"""
import chromadb
from app.config import Config

_client = chromadb.PersistentClient(path=Config.VECTOR_DB_PATH)

collection = _client.get_or_create_collection(
    name="posts",
    configuration={"hnsw": {"space": "cosine"}},
    embedding_function=None,
)


def upsert(ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]):
    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=documents,
        metadatas=metadatas,
    )


def clear():
    """컬렉션의 청크를 전부 삭제 (reindex_all 에서 처음부터 다시 만들 때)"""
    ids = collection.get(include=[])["ids"]  # 내용 없이 id 만 가져옴
    if ids:
        collection.delete(ids=ids)


def delete_by_post(post_id: int):
    collection.delete(where={"post_id" : post_id})


def query(embedding: list[float], top_k: int = 5, where: dict | None = None) -> list[dict]:
    """질문 벡터와 가까운 청크 top_k 개 → [{id, document, metadata, distance}] (가까운 순)
    distance 는 cosine 거리 (0 에 가까울수록 비슷함, 유사도 = 1 - distance)
    """
    res = collection.query(
        query_embeddings=[embedding],  # 질문 1개도 리스트로 감쌈
        n_results=top_k,
        where=where,
    )
    # 결과는 질문별로 한 겹 더 감싸져 있음 → [0] 으로 첫 번째(유일한) 질문의 결과를 꺼냄
    return [
        {"id": id_, "document": doc, "metadata": meta, "distance": dist}
        for id_, doc, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]