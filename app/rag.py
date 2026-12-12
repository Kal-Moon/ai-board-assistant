import argparse
import math
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.database import (
    delete_post_chunks,
    get_post,
    init_db,
    list_all_chunks,
    list_all_post_ids,
    list_unindexed_post_ids,
    replace_post_chunks,
)

load_dotenv()

DEFAULT_CHAT_MODEL = "gemini-4-hydrogen"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = 768
EMBED_BATCH_SIZE = 100
DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 100
DEFAULT_TOP_K = 3
DEFAULT_MIN_SCORE = 0.65

INSUFFICIENT_EVIDENCE_MESSAGE = (
    "해당 질문은 게시판에 없는 내용이라 답변하기 어렵습니다. "
    "게시판과 관련된 질문을 입력해 주세요."
)

INSUFFICIENT_EVIDENCE_MARKERS = ("게시판에 없는 내용", "근거가 부족")

RAG_SYSTEM_PROMPT = """당신은 학습 게시판의 AI 도우미입니다.
반드시 제공된 [참고 게시글]의 내용만을 근거로 한국어로 간결하고 정확하게 답변하세요.

규칙:
1. 참고 게시글에 없는 정보는 추측하거나 지어내지 마세요.
2. 답변에 근거가 된 게시글의 ID와 제목을 `[게시글 #ID: 제목]` 형식으로 명시하세요.
3. 제공된 참고 게시글만으로 질문에 답할 근거가 부족하거나 게시판과 무관한 질문이면 다른 설명 없이 정확히 "해당 질문은 게시판에 없는 내용이라 답변하기 어렵습니다."라고만 답하세요."""


class RagConfigError(RuntimeError):
    """Raised when required LLM API configuration is missing."""


class RagRuntimeError(RuntimeError):
    """Raised when an upstream LLM or embedding API call fails."""


def has_gemini_api_key() -> bool:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    return bool(api_key) and api_key != "your_api_key_here"


def get_chat_model() -> str:
    return os.getenv("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL).strip() or DEFAULT_CHAT_MODEL


def get_embedding_model() -> str:
    return (
        os.getenv("GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip()
        or DEFAULT_EMBEDDING_MODEL
    )


def get_min_score() -> float:
    raw = os.getenv("RAG_MIN_SCORE", "").strip()
    if not raw:
        return DEFAULT_MIN_SCORE
    try:
        return float(raw)
    except ValueError:
        return DEFAULT_MIN_SCORE


def get_gemini_client() -> genai.Client:
    if not has_gemini_api_key():
        raise RagConfigError(
            "GEMINI_API_KEY가 설정되지 않았습니다. .env 파일에 Google AI Studio에서 발급받은 무료 API 키를 입력해 주세요."
        )
    return genai.Client(api_key=os.getenv("GEMINI_API_KEY", "").strip())


def ask_llm(prompt: str, system_prompt: str | None = None) -> str:
    """Send a simple generation request to the configured Gemini model."""
    client = get_gemini_client()
    config = types.GenerateContentConfig(temperature=0.2)
    if system_prompt:
        config.system_instruction = system_prompt

    try:
        response = client.models.generate_content(
            model=get_chat_model(),
            contents=prompt,
            config=config,
        )
    except Exception as exc:
        raise RagRuntimeError(f"Gemini LLM 호출 중 오류가 발생했습니다: {exc}") from exc

    return (response.text or "").strip()


def embed_texts(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> list[list[float]]:
    """Generate embedding vectors for a list of text chunks using Gemini Embeddings."""
    if not texts:
        return []
    client = get_gemini_client()
    model = get_embedding_model()
    config = types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=DEFAULT_EMBEDDING_DIM,
    )

    vectors: list[list[float]] = []
    try:
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[i : i + EMBED_BATCH_SIZE]
            response = client.models.embed_content(
                model=model,
                contents=batch,
                config=config,
            )
            embeddings = response.embeddings or []
            vectors.extend(list(item.values or []) for item in embeddings)
    except Exception as exc:
        raise RagRuntimeError(f"Gemini 임베딩 생성 중 오류가 발생했습니다: {exc}") from exc

    return vectors


def build_post_document(post: dict[str, Any]) -> str:
    """Convert a board post (title, tags, body, comments) into a searchable document."""
    tags_text = ", ".join(post.get("tags") or []) or "없음"
    lines = [
        f"제목: {post['title']}",
        f"태그: {tags_text}",
    ]

    body = (post.get("body") or "").strip()
    if body:
        lines.append(f"본문:\n{body}")

    comments = post.get("comments") or []
    if comments:
        comment_lines = [f"- {c['author']}: {c['body']}" for c in comments]
        lines.append("댓글:\n" + "\n".join(comment_lines))

    return "\n".join(lines).strip()


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into overlapping chunks while preferring line/space boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상이어야 합니다.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap은 0 이상이고 chunk_size보다 작아야 합니다.")

    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    text_len = len(cleaned)

    while start < text_len:
        end = min(start + chunk_size, text_len)
        if end < text_len:
            boundary = max(
                cleaned.rfind("\n", start + chunk_size // 2, end),
                cleaned.rfind(" ", start + chunk_size // 2, end),
            )
            if boundary > start:
                end = boundary

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= text_len:
            break
        start = max(end - chunk_overlap, start + 1)

    return chunks


def _build_post_chunks(
    post: dict[str, Any],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    doc = build_post_document(post)
    raw_chunks = chunk_text(doc, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    if len(raw_chunks) <= 1:
        return raw_chunks

    header = f"[게시글 #{post['id']} | 제목: {post['title']}]"
    return [
        chunk if idx == 0 else f"{header}\n{chunk}"
        for idx, chunk in enumerate(raw_chunks)
    ]


def index_posts(
    post_ids: list[int],
    db_path: Path | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> dict[str, int]:
    """Build chunks and embeddings for the given posts and store them in SQLite."""
    init_db(db_path=db_path)

    post_chunks_plan: list[tuple[int, str, list[str]]] = []
    all_texts: list[str] = []

    for post_id in post_ids:
        post = get_post(post_id, db_path=db_path)
        if post is None:
            delete_post_chunks(post_id, db_path=db_path)
            continue
        chunks = _build_post_chunks(post, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        if not chunks:
            delete_post_chunks(post_id, db_path=db_path)
            continue
        post_chunks_plan.append((post["id"], post["title"], chunks))
        all_texts.extend(chunks)

    if not all_texts:
        return {"indexed_posts": 0, "indexed_chunks": 0}

    all_embeddings = embed_texts(all_texts, task_type="RETRIEVAL_DOCUMENT")

    cursor = 0
    total_chunks = 0
    for post_id, post_title, chunks in post_chunks_plan:
        count = len(chunks)
        chunk_embeddings = all_embeddings[cursor : cursor + count]
        replace_post_chunks(
            post_id=post_id,
            post_title=post_title,
            chunks=chunks,
            embeddings=chunk_embeddings,
            db_path=db_path,
        )
        cursor += count
        total_chunks += count

    return {"indexed_posts": len(post_chunks_plan), "indexed_chunks": total_chunks}


def index_post(post_id: int, db_path: Path | None = None) -> int:
    """Index or re-index a single post."""
    result = index_posts([post_id], db_path=db_path)
    return result["indexed_chunks"]


def reindex_all(db_path: Path | None = None) -> dict[str, int]:
    """Re-index every post in the board database."""
    init_db(db_path=db_path)
    return index_posts(list_all_post_ids(db_path=db_path), db_path=db_path)


def ensure_indexed(db_path: Path | None = None) -> dict[str, int]:
    """Lazily index any posts that do not yet exist in post_chunks."""
    init_db(db_path=db_path)
    missing_ids = list_unindexed_post_ids(db_path=db_path)
    if not missing_ids:
        return {"indexed_posts": 0, "indexed_chunks": 0}
    return index_posts(missing_ids, db_path=db_path)


def try_sync_post_index(post_id: int, db_path: Path | None = None) -> bool:
    """
    Sync a post's RAG index after create/update/comment.
    If the API key is not configured or the call fails, remove stale chunks so the
    post will be indexed on the next RAG query without breaking board CRUD.
    """
    if not has_gemini_api_key():
        delete_post_chunks(post_id, db_path=db_path)
        return False
    try:
        index_post(post_id, db_path=db_path)
        return True
    except (RagConfigError, RagRuntimeError):
        delete_post_chunks(post_id, db_path=db_path)
        return False


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def search_chunks(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    min_score: float | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Embed the query and return top-k chunks above min_score."""
    threshold = get_min_score() if min_score is None else min_score
    ensure_indexed(db_path=db_path)
    stored_chunks = list_all_chunks(db_path=db_path)
    if not stored_chunks:
        return []

    query_embedding = embed_texts([query], task_type="RETRIEVAL_QUERY")[0]
    scored: list[dict[str, Any]] = []
    for chunk in stored_chunks:
        score = cosine_similarity(query_embedding, chunk["embedding"])
        if score >= threshold:
            scored.append(
                {
                    "post_id": chunk["post_id"],
                    "title": chunk["post_title"],
                    "chunk_index": chunk["chunk_index"],
                    "content": chunk["content"],
                    "score": round(score, 4),
                }
            )

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


def _is_insufficient_evidence(answer: str) -> bool:
    return any(marker in answer for marker in INSUFFICIENT_EVIDENCE_MARKERS)


def ask_rag(
    question: str,
    top_k: int = DEFAULT_TOP_K,
    min_score: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Answer a question using Top-k retrieved board chunks with source citations."""
    hits = search_chunks(
        query=question,
        top_k=top_k,
        min_score=min_score,
        db_path=db_path,
    )
    if not hits:
        return {
            "answer": INSUFFICIENT_EVIDENCE_MESSAGE,
            "sources": [],
            "grounded": False,
        }

    context_blocks = [
        f"[참고 {idx} | 게시글 #{hit['post_id']} | 제목: {hit['title']}]\n{hit['content']}"
        for idx, hit in enumerate(hits, start=1)
    ]
    user_prompt = (
        "[참고 게시글]\n"
        + "\n\n---\n\n".join(context_blocks)
        + f"\n\n[사용자 질문]\n{question}"
    )

    answer = ask_llm(prompt=user_prompt, system_prompt=RAG_SYSTEM_PROMPT)
    if _is_insufficient_evidence(answer):
        return {
            "answer": INSUFFICIENT_EVIDENCE_MESSAGE,
            "sources": [],
            "grounded": False,
        }

    seen_posts: dict[int, dict[str, Any]] = {}
    for hit in hits:
        pid = hit["post_id"]
        if pid not in seen_posts or hit["score"] > seen_posts[pid]["score"]:
            seen_posts[pid] = {
                "post_id": pid,
                "title": hit["title"],
                "score": hit["score"],
            }
    sources = sorted(seen_posts.values(), key=lambda s: s["score"], reverse=True)

    return {
        "answer": answer,
        "sources": sources,
        "grounded": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Gemini RAG CLI for AI Board Assistant.")
    parser.add_argument("--ping", metavar="PROMPT", help="단순 Gemini LLM API 호출 테스트")
    parser.add_argument("--reindex", action="store_true", help="전체 게시글 RAG 인덱스 재구축")
    parser.add_argument("--ask", metavar="QUESTION", help="RAG 기반 질의응답 테스트")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="Top-k 검색 개수")
    args = parser.parse_args()

    if args.ping:
        print(ask_llm(args.ping))
        return

    if args.reindex:
        result = reindex_all()
        print(
            f"[rag] 게시글 {result['indexed_posts']}개, "
            f"chunk {result['indexed_chunks']}개 임베딩 적재 완료."
        )
        return

    if args.ask:
        result = ask_rag(args.ask, top_k=args.top_k)
        print("=== 답변 ===")
        print(result["answer"])
        print("\n=== 참고 게시글 ===")
        if not result["sources"]:
            print("(없음)")
        for src in result["sources"]:
            print(f"- #{src['post_id']} {src['title']} (score={src['score']})")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
