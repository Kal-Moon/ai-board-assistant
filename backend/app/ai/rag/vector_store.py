"""벡터 DB 접근은 이 파일에서만. (MySQL 은 정본 데이터, 벡터 DB 는 검색용 사본)

TODO(D2): 벡터 DB 선택 (로컬에서 바로 되는 Chroma 추천)
- 각 청크 id: f"post-{post_id}-{i}"
- metadata: {"post_id": ..., "category_id": ..., "has_accepted": ...}
"""


def upsert(ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]):
    raise NotImplementedError  # TODO(D2)


def delete_by_post(post_id: int):
    raise NotImplementedError  # TODO(D2)


def query(embedding: list[float], top_k: int = 5, where: dict | None = None) -> list[dict]:
    raise NotImplementedError  # TODO(D2)
