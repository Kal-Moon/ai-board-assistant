"""RAG: 게시글을 chunk로 나눠 Chroma에 색인하고, 질문과 비슷한 chunk를 찾아 출처가 있는 답을 만든다.

색인 다시 만들기:
    uv run python rag.py              # 현재 임베딩 모델의 색인을 비우고 다시 만든다
    uv run python rag.py --if-empty   # 색인이 비어 있을 때만 만든다
"""

import argparse
import re
import sys

import chromadb
from chromadb.config import Settings
from chromadb.errors import NotFoundError

import config
import db
import llm


class IndexNotReady(Exception):
    """현재 임베딩 모델로 만든 색인이 비어 있을 때 던진다."""


# --- chunk 분할 ---

PARAGRAPH_BREAK = "\n\n"


def _units(text, size):
    """텍스트를 (앞에 붙일 구분자, 조각) 목록으로 나눈다.

    문단 단위로 나누고, size보다 긴 문단은 문장 단위로, 그래도 긴 문장은 글자 수로 자른다.
    """
    units = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            units.append((PARAGRAPH_BREAK, paragraph))
            continue
        separator = PARAGRAPH_BREAK
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", paragraph):
            sentence = sentence.strip()
            for start in range(0, len(sentence), size):
                units.append((separator, sentence[start : start + size]))
                separator = " "
    return units


def split_text(text, size, overlap):
    """text를 size자 안팎의 chunk로 나눈다.

    두 번째 chunk부터는 앞 chunk의 마지막 overlap자를 앞에 붙인다.
    그래서 chunk 길이는 최대 size + overlap + 1자가 될 수 있다.
    """
    if size <= 0:
        raise ValueError("size는 1 이상이어야 합니다.")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap은 0 이상이고 size보다 작아야 합니다.")

    chunks = []
    current = ""
    fresh = 0  # current에서 overlap으로 가져온 부분을 뺀 새 내용의 길이
    for separator, unit in _units(text, size):
        if not current:
            current, fresh = unit, len(unit)
        elif fresh + len(separator) + len(unit) <= size:
            current += separator + unit
            fresh += len(separator) + len(unit)
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail} {unit}" if tail else unit
            fresh = len(unit)
    if current:
        chunks.append(current)
    return chunks


# --- 게시글 -> chunk ---

CHUNK_TYPE_LABELS = {"body": "본문", "comments": "댓글"}


def post_to_documents(post):
    """게시글 하나를 RAG 문서로 바꾼다. 본문과 댓글 묶음을 따로 만든다."""
    documents = [{"chunk_type": "body", "text": post["body"]}]
    if post["comments"]:
        comments = "\n\n".join(f"{comment['author']}: {comment['body']}" for comment in post["comments"])
        documents.append({"chunk_type": "comments", "text": comments})
    return documents


def chunk_prefix(post, chunk_type):
    tags = ", ".join(post["tags"]) or "없음"
    return f"[제목] {post['title']} [태그] {tags} [{CHUNK_TYPE_LABELS[chunk_type]}]\n"


def strip_prefix(chunk_text):
    return chunk_text.split("\n", 1)[1] if "\n" in chunk_text else chunk_text


def build_chunks(post):
    """게시글을 Chroma에 넣을 chunk 목록으로 바꾼다."""
    chunks = []
    for document in post_to_documents(post):
        chunk_type = document["chunk_type"]
        pieces = split_text(document["text"], config.CHUNK_SIZE, config.CHUNK_OVERLAP)
        for index, piece in enumerate(pieces):
            chunks.append(
                {
                    "id": f"post-{post['id']}-{chunk_type}-{index}",
                    "text": chunk_prefix(post, chunk_type) + piece,
                    "metadata": {
                        "post_id": post["id"],
                        "chunk_type": chunk_type,
                        "chunk_index": index,
                        "title": post["title"],
                        "tags": ",".join(post["tags"]),
                        "created_at": post["created_at"],
                    },
                }
            )
    return chunks


# --- embedding ---

def embed_chunks(chunks):
    """chunk 본문을 한 번에 묶어서 embedding한다."""
    return llm.embed([chunk["text"] for chunk in chunks])


def embed_query(text):
    return llm.embed([text])[0]


# --- Chroma 저장소. Chroma를 직접 다루는 코드는 여기에만 둔다. 임베딩 모델마다 컬렉션을 따로 쓴다 ---

ADD_BATCH_SIZE = 200
NAME_MAX_LENGTH = 63

_clients = {}


def _client():
    path = str(config.CHROMA_PATH)
    if path not in _clients:
        _clients[path] = chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))
    return _clients[path]


def collection_name():
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", config.EMBEDDING_MODEL).strip("-").lower() or "default"
    return f"posts-{slug}"[:NAME_MAX_LENGTH].rstrip("-")


def _collection():
    return _client().get_or_create_collection(
        name=collection_name(),
        configuration={"hnsw": {"space": "cosine"}},
        metadata={
            "embedding_model": config.EMBEDDING_MODEL,
            "chunk_size": config.CHUNK_SIZE,
            "chunk_overlap": config.CHUNK_OVERLAP,
        },
        embedding_function=None,
    )


def store_count():
    return _collection().count()


def store_reset():
    """현재 임베딩 모델의 컬렉션을 비운다."""
    try:
        _client().delete_collection(collection_name())
    except (NotFoundError, ValueError):
        pass


def store_delete(post_id):
    _collection().delete(where={"post_id": post_id})


def store_add(chunks, vectors):
    collection = _collection()
    for start in range(0, len(chunks), ADD_BATCH_SIZE):
        batch = chunks[start : start + ADD_BATCH_SIZE]
        collection.add(
            ids=[chunk["id"] for chunk in batch],
            embeddings=vectors[start : start + ADD_BATCH_SIZE],
            documents=[chunk["text"] for chunk in batch],
            metadatas=[chunk["metadata"] for chunk in batch],
        )


def store_query(vector, top_k):
    """유사도가 높은 순서로 chunk를 돌려준다. score는 코사인 유사도(1 - 거리)다."""
    collection = _collection()
    total = collection.count()
    if total == 0:
        return []
    result = collection.query(
        query_embeddings=[vector],
        n_results=min(top_k, total),
        include=["documents", "metadatas", "distances"],
    )
    hits = []
    for text, metadata, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        hits.append(
            {
                "post_id": metadata["post_id"],
                "title": metadata["title"],
                "chunk_type": metadata["chunk_type"],
                "chunk_index": metadata["chunk_index"],
                "text": text,
                "score": round(1 - distance, 4),
            }
        )
    return hits


# --- 색인 ---

def index_post(conn, post_id):
    """게시글 하나의 chunk를 지우고 다시 만든다. 만든 chunk 수를 돌려준다."""
    post = db.get_post(conn, post_id)
    if post is None:
        store_delete(post_id)
        return 0
    chunks = build_chunks(post)
    vectors = embed_chunks(chunks)
    store_delete(post_id)
    store_add(chunks, vectors)
    return len(chunks)


def rebuild(conn):
    """현재 임베딩 모델의 색인을 비우고 모든 게시글을 다시 색인한다."""
    chunks = []
    post_ids = db.list_post_ids(conn)
    for post_id in post_ids:
        chunks.extend(build_chunks(db.get_post(conn, post_id)))
    vectors = embed_chunks(chunks)
    store_reset()
    store_add(chunks, vectors)
    return {"posts": len(post_ids), "chunks": len(chunks), "collection": collection_name()}


# --- 검색 ---

CHUNKS_PER_POST = 3


def search_chunks(query, top_k=None):
    """질문과 가장 비슷한 chunk를 유사도 순으로 돌려준다."""
    if store_count() == 0:
        raise IndexNotReady(
            f"임베딩 모델 '{config.EMBEDDING_MODEL}'의 색인이 비어 있습니다. "
            "`uv run python rag.py`를 실행하거나 POST /api/rag/reindex를 호출하세요."
        )
    return store_query(embed_query(query), top_k or config.RAG_TOP_K)


def group_by_post(hits):
    """chunk 검색 결과를 게시글 단위로 묶는다. 게시글 점수는 그 게시글 chunk 중 최고 점수다."""
    posts = {}
    for hit in sorted(hits, key=lambda item: item["score"], reverse=True):
        post = posts.setdefault(
            hit["post_id"],
            {"post_id": hit["post_id"], "title": hit["title"], "score": hit["score"], "chunks": []},
        )
        post["chunks"].append(hit)
    return list(posts.values())


def search_posts(query, top_k):
    """질문과 비슷한 게시글을 top_k개까지 돌려준다."""
    hits = search_chunks(query, top_k * CHUNKS_PER_POST)
    return group_by_post(hits)[:top_k]


# --- 질문 답변 ---

INSUFFICIENT_ANSWER = "게시판에서 관련 내용을 충분히 찾지 못했습니다. 새 글로 질문해 보세요."

SYSTEM_PROMPT = """당신은 학습 게시판의 질문 답변 도우미입니다.
아래 [게시글 자료]에 있는 내용만 근거로 사용자의 질문에 한국어로 답하세요.

규칙:
- 자료에 없는 내용은 추측하거나 일반 지식으로 보충하지 않습니다.
- 근거로 사용한 문장 끝에 [게시글 ID] 형태로 출처를 표시합니다. 예: [게시글 3]
- 자료가 질문과 관련이 없거나 답하기에 부족하면 insufficient를 true로 하고, answer에는 근거가 부족하다고 적습니다.

반드시 아래 JSON 객체 하나만 출력하세요.
{"answer": "답변 문장", "used_post_ids": [근거로 사용한 게시글 ID 숫자], "insufficient": false}"""


def build_context(posts):
    blocks = []
    for post in posts:
        lines = [f"[게시글 {post['post_id']}] 제목: {post['title']}"]
        for chunk in sorted(post["chunks"], key=lambda item: (item["chunk_type"], item["chunk_index"])):
            lines.append(f"({CHUNK_TYPE_LABELS[chunk['chunk_type']]}) {strip_prefix(chunk['text'])}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _sources(posts):
    return [{"post_id": post["post_id"], "title": post["title"], "score": post["score"]} for post in posts]


def answer_question(question, top_k=None):
    """게시판 데이터를 검색해 출처가 있는 답변을 만든다."""
    hits = search_chunks(question, top_k)
    relevant = [hit for hit in hits if hit["score"] >= config.RAG_MIN_SCORE]
    if not relevant:
        return {"answer": INSUFFICIENT_ANSWER, "sources": [], "insufficient": True}

    posts = group_by_post(relevant)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"[게시글 자료]\n{build_context(posts)}\n\n[질문]\n{question}"},
    ]
    reply = llm.chat(messages, json_mode=True)
    data = llm.parse_json(reply.text)

    # 모델이 JSON을 지키지 않으면 응답 전체를 답변으로 쓰고, 검색된 게시글을 모두 출처로 둔다.
    if data is None or not isinstance(data.get("answer"), str) or not data["answer"].strip():
        return {"answer": reply.text.strip() or INSUFFICIENT_ANSWER, "sources": _sources(posts), "insufficient": False}

    if data.get("insufficient") is True:
        return {"answer": data["answer"].strip(), "sources": [], "insufficient": True}

    # 출처 목록은 모델 출력이 아니라 검색 결과에서 만든다. 모델이 고른 ID는 검색된 범위 안에서만 인정한다.
    used_ids = data.get("used_post_ids")
    used = [post for post in posts if isinstance(used_ids, list) and post["post_id"] in used_ids]
    return {"answer": data["answer"].strip(), "sources": _sources(used or posts), "insufficient": False}


# --- 명령줄 실행 ---

def main():
    parser = argparse.ArgumentParser(description="게시글 RAG 색인을 만든다.")
    parser.add_argument("--if-empty", action="store_true", help="색인이 이미 있으면 그대로 두고 정상 종료한다")
    args = parser.parse_args()

    problem = llm.embedding_ready()
    if problem:
        print(f"색인을 만들 수 없습니다: {problem}")
        return 1

    existing = store_count()
    if args.if_empty and existing:
        print(f"색인이 이미 있습니다. (chunk {existing}개, 컬렉션 {collection_name()})")
        return 0

    conn = db.connect()
    db.init_db(conn)
    try:
        if not db.list_post_ids(conn):
            print("게시글이 없습니다. 먼저 'uv run python seed.py'를 실행하세요.")
            return 1
        result = rebuild(conn)
    except llm.LLMError as error:
        print(f"색인을 만들지 못했습니다: {error}")
        return 1
    finally:
        conn.close()

    print(
        f"게시글 {result['posts']}개를 chunk {result['chunks']}개로 색인했습니다. "
        f"(임베딩 모델 {config.EMBEDDING_MODEL}, 컬렉션 {result['collection']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
