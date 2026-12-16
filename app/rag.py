import argparse
from datetime import datetime, timedelta
import math
import os
import re
import time
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.database import (
    delete_post_chunks,
    ensure_fts_synced,
    get_post,
    init_db,
    list_all_chunks,
    list_all_post_ids,
    list_posts,
    list_unindexed_post_ids,
    replace_post_chunks,
    search_fts_trigram,
)

load_dotenv()

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = 768
EMBED_BATCH_SIZE = 100
DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 100
DEFAULT_TOP_K = 3
DEFAULT_MIN_SCORE = 0.65
RRF_K = 60
HYBRID_VECTOR_FLOOR = 0.45

SearchMode = Literal["hybrid", "vector"]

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

_KOREAN_PARTICLES = (
    "에서는",
    "에서도",
    "으로는",
    "으로도",
    "인가요",
    "뭔가요",
    "알려줘",
    "설명해줘",
    "궁금합니다",
    "궁금해요",
    "추천해줘",
    "할까요",
    "될까요",
    "있나요",
    "하나요",
    "에서",
    "으로",
    "이란",
    "까지",
    "부터",
    "처럼",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "의",
    "에",
    "로",
    "와",
    "과",
    "도",
    "만",
    "랑",
)

_QUERY_STOPWORDS = {
    "뭐야",
    "뭔가요",
    "무엇",
    "어떻게",
    "언제",
    "어디",
    "누구",
    "알려줘",
    "설명해줘",
    "궁금합니다",
    "궁금해요",
    "추천해줘",
    "있나요",
    "인가요",
    "할까요",
    "될까요",
    "하나요",
    "안녕하세요",
    "안녕",
    "관련",
    "대해",
    "대한",
    "내용",
    "질문",
    "답변",
    "차이",
    "이유",
    "방법",
    "정리",
    "비교",
    "사용",
    "경우",
    "때문",
    "어느",
    "어떤",
    "무슨",
    "이거",
    "저거",
    "그거",
    "게시글",
    "게시판",
    "추천",
    "설명",
    "알려",
    "주세요",
    "해주세요",
}

_TOKEN_PATTERN = re.compile(r"-?[a-zA-Z0-9][a-zA-Z0-9._+-]*|[가-힣]+")


class RagConfigError(RuntimeError):
    """Raised when required LLM API configuration is missing."""


class RagRuntimeError(RuntimeError):
    """Raised when an upstream LLM or embedding API call fails."""


def get_api_key() -> str:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    google_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if gemini_key and gemini_key != "your_api_key_here" and gemini_key.startswith("AIza"):
        return gemini_key
    if google_key and google_key != "your_api_key_here":
        return google_key
    if gemini_key and gemini_key != "your_api_key_here":
        return gemini_key
    return ""


def has_gemini_api_key() -> bool:
    return bool(get_api_key())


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
    api_key = get_api_key()
    if not api_key:
        raise RagConfigError(
            "GEMINI_API_KEY가 설정되지 않았습니다. .env 파일에 Google AI Studio에서 발급받은 무료 API 키를 입력해 주세요."
        )
    return genai.Client(api_key=api_key)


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


def _parse_retry_delay_seconds(error_text: str, default: float = 62.0) -> float:
    match = re.search(r"retry in\s+(\d+(?:\.\d+)?)s", error_text, re.IGNORECASE)
    if match:
        return min(max(float(match.group(1)) + 2.0, 5.0), 90.0)
    return default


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

    batch_size = min(EMBED_BATCH_SIZE, 80)
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        for attempt in range(4):
            try:
                response = client.models.embed_content(
                    model=model,
                    contents=batch,
                    config=config,
                )
                embeddings = response.embeddings or []
                vectors.extend(list(item.values or []) for item in embeddings)
                break
            except Exception as exc:
                err_text = str(exc)
                if "429" in err_text and "RESOURCE_EXHAUSTED" in err_text and attempt < 3:
                    delay = _parse_retry_delay_seconds(err_text)
                    time.sleep(delay)
                    continue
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
    """Lazily index any posts missing from post_chunks and keep FTS5 synchronized."""
    init_db(db_path=db_path)
    missing_ids = list_unindexed_post_ids(db_path=db_path)
    result = (
        index_posts(missing_ids, db_path=db_path)
        if missing_ids
        else {"indexed_posts": 0, "indexed_chunks": 0}
    )
    ensure_fts_synced(db_path=db_path)
    return result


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


def _strip_korean_particle(token: str) -> str:
    for suffix in _KOREAN_PARTICLES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 2:
            return token[: -len(suffix)]
    return token


def extract_query_terms(query: str) -> list[str]:
    """Extract normalized search terms for SQLite FTS5 keyword retrieval."""
    raw_tokens = _TOKEN_PATTERN.findall(query)
    terms: list[str] = []
    seen: set[str] = set()

    for raw in raw_tokens:
        is_korean = bool(re.fullmatch(r"[가-힣]+", raw))
        token = _strip_korean_particle(raw) if is_korean else raw
        lowered = token.lower()

        if len(lowered) < 2:
            continue
        if lowered in _QUERY_STOPWORDS:
            continue
        if lowered not in seen:
            seen.add(lowered)
            terms.append(token)

    return terms


def _matches_short_term(text_lower: str, term_lower: str) -> bool:
    if re.fullmatch(r"[가-힣]+", term_lower):
        return term_lower in text_lower
    pattern = rf"(?<![a-z0-9]){re.escape(term_lower)}(?![a-z0-9])"
    return bool(re.search(pattern, text_lower))


def _search_keyword_ranks(
    query: str,
    stored_chunks: list[dict[str, Any]],
    limit: int,
    db_path: Path | None = None,
) -> dict[int, int]:
    """Return {chunk_id: 1-based keyword rank} using SQLite FTS5 trigram BM25 + short-term match."""
    terms = extract_query_terms(query)
    if not terms:
        return {}

    trigram_terms = [t for t in terms if len(t) >= 3]
    short_terms = [t.lower() for t in terms if len(t) == 2]

    fts_rows = search_fts_trigram(trigram_terms, limit=limit, db_path=db_path)
    bm25_by_id: dict[int, float] = {row["chunk_id"]: row["bm25_score"] for row in fts_rows}

    chunk_by_id = {int(c["id"]): c for c in stored_chunks}
    candidate_ids: set[int] = set(bm25_by_id.keys())

    if short_terms:
        for chunk in stored_chunks:
            text_lower = f"{chunk['post_title']}\n{chunk['content']}".lower()
            if any(_matches_short_term(text_lower, term) for term in short_terms):
                candidate_ids.add(int(chunk["id"]))

    if not candidate_ids:
        return {}

    scored_candidates: list[tuple[int, int, float]] = []
    lowered_terms = [t.lower() for t in terms]
    for cid in candidate_ids:
        chunk = chunk_by_id.get(cid)
        if chunk is None:
            continue
        text_lower = f"{chunk['post_title']}\n{chunk['content']}".lower()
        match_count = sum(
            1
            for term in lowered_terms
            if (term in text_lower if len(term) >= 3 else _matches_short_term(text_lower, term))
        )
        if match_count == 0:
            continue
        bm25_val = bm25_by_id.get(cid, 0.0)
        scored_candidates.append((cid, match_count, bm25_val))

    # Higher distinct term matches first, then stronger (more negative) FTS5 BM25 score.
    scored_candidates.sort(key=lambda item: (-item[1], item[2]))
    return {cid: rank for rank, (cid, _, _) in enumerate(scored_candidates[:limit], start=1)}


def search_chunks(
    query: str,
    top_k: int = DEFAULT_TOP_K,
    min_score: float | None = None,
    db_path: Path | None = None,
    mode: SearchMode = "hybrid",
    query_embedding: list[float] | None = None,
) -> list[dict[str, Any]]:
    """
    Search stored board chunks.
    - mode='vector': cosine similarity >= min_score only.
    - mode='hybrid': Vector cosine similarity + SQLite FTS5 keyword search fused with RRF (k=60).
    """
    threshold = get_min_score() if min_score is None else min_score
    ensure_indexed(db_path=db_path)
    stored_chunks = list_all_chunks(db_path=db_path)
    if not stored_chunks:
        return []

    q_vec = (
        query_embedding
        if query_embedding is not None
        else embed_texts([query], task_type="RETRIEVAL_QUERY")[0]
    )

    vector_scored: list[tuple[dict[str, Any], float]] = [
        (chunk, cosine_similarity(q_vec, chunk["embedding"]))
        for chunk in stored_chunks
    ]
    vector_scored.sort(key=lambda item: item[1], reverse=True)

    if mode == "vector":
        hits = [
            {
                "post_id": chunk["post_id"],
                "title": chunk["post_title"],
                "chunk_index": chunk["chunk_index"],
                "content": chunk["content"],
                "score": round(score, 4),
                "vector_score": round(score, 4),
            }
            for chunk, score in vector_scored
            if score >= threshold
        ]
        return hits[:top_k]

    candidate_limit = max(top_k * 5, 20)
    vector_ranks: dict[int, int] = {}
    vector_score_by_id: dict[int, float] = {}
    chunk_by_id: dict[int, dict[str, Any]] = {}

    for rank, (chunk, score) in enumerate(vector_scored, start=1):
        cid = int(chunk["id"])
        chunk_by_id[cid] = chunk
        vector_score_by_id[cid] = score
        if rank <= candidate_limit and score >= threshold:
            vector_ranks[cid] = rank

    fts_ranks = _search_keyword_ranks(
        query=query,
        stored_chunks=stored_chunks,
        limit=candidate_limit,
        db_path=db_path,
    )

    # Keep keyword candidates only if they aren't total vector gibberish (or if vector had no hit, require floor).
    valid_fts_ranks = {
        cid: rank
        for cid, rank in fts_ranks.items()
        if vector_score_by_id.get(cid, 0.0) >= HYBRID_VECTOR_FLOOR
    }

    candidate_ids = set(vector_ranks.keys()) | set(valid_fts_ranks.keys())
    if not candidate_ids:
        return []

    # Also record vector rank for FTS-rescued candidates within candidate_limit for fair RRF fusion.
    all_vector_rank = {int(chunk["id"]): rank for rank, (chunk, _) in enumerate(vector_scored, start=1)}

    fused: list[dict[str, Any]] = []
    for cid in candidate_ids:
        v_rank = vector_ranks.get(cid)
        if v_rank is None and all_vector_rank.get(cid, candidate_limit + 1) <= candidate_limit:
            v_rank = all_vector_rank[cid]
        f_rank = valid_fts_ranks.get(cid)

        rrf_score = (1.0 / (RRF_K + v_rank) if v_rank is not None else 0.0) + (
            1.0 / (RRF_K + f_rank) if f_rank is not None else 0.0
        )
        chunk = chunk_by_id[cid]
        fused.append(
            {
                "post_id": chunk["post_id"],
                "title": chunk["post_title"],
                "chunk_index": chunk["chunk_index"],
                "content": chunk["content"],
                "score": round(rrf_score, 4),
                "vector_score": round(vector_score_by_id.get(cid, 0.0), 4),
                "fts_rank": f_rank,
            }
        )

    fused.sort(key=lambda item: (item["score"], item["vector_score"]), reverse=True)
    return fused[:top_k]


def _parse_iso_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _matches_post_filters(
    post: dict[str, Any],
    *,
    tag: str | None,
    cutoff: datetime | None,
) -> bool:
    if tag is not None:
        target = tag.lower()
        tags = post.get("tags") or []
        if not any(isinstance(t, str) and t.strip().lower() == target for t in tags):
            return False

    if cutoff is not None:
        created = _parse_iso_datetime(post.get("created_at"))
        if created is None or created < cutoff:
            return False

    return True


def _build_snippet(text: str, max_len: int = 200) -> str:
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1].rstrip() + "…"


def search_similar_posts(
    query: str = "",
    top_k: int = 5,
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid",
    tag: str | None = None,
    days: int | None = None,
    min_score: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Search similar board posts without invoking LLM answer generation."""
    cleaned_query = query.strip()
    cleaned_tag = tag.strip() if isinstance(tag, str) and tag.strip() else None
    cutoff = (datetime.now() - timedelta(days=days)) if days is not None else None

    all_posts = list_posts(db_path=db_path)
    posts_by_id = {int(post["id"]): post for post in all_posts}

    if not cleaned_query:
        matched = [
            post
            for post in all_posts
            if _matches_post_filters(post, tag=cleaned_tag, cutoff=cutoff)
        ]
        hits = [
            {
                "post_id": int(post["id"]),
                "title": post["title"],
                "author": post["author"],
                "tags": post.get("tags") or [],
                "comment_count": int(post.get("comment_count", 0)),
                "created_at": post["created_at"],
                "score": 1.0,
                "vector_score": None,
                "snippet": _build_snippet(post.get("body") or post["title"]),
            }
            for post in matched[:top_k]
        ]
        return {
            "query": cleaned_query,
            "mode": mode,
            "tag_filter": cleaned_tag,
            "days_filter": days,
            "total_matched": len(matched),
            "posts": hits,
        }

    if mode == "keyword":
        terms = extract_query_terms(cleaned_query)
        if not terms:
            terms = [tok for tok in cleaned_query.split() if len(tok) >= 2]
        lowered_terms = [t.lower() for t in terms]

        scored_posts: list[tuple[float, dict[str, Any]]] = []
        for post in all_posts:
            if not _matches_post_filters(post, tag=cleaned_tag, cutoff=cutoff):
                continue
            title_lower = (post.get("title") or "").lower()
            tags_lower = " ".join(post.get("tags") or []).lower()
            body_lower = (post.get("body") or "").lower()
            score = 0.0
            for term in lowered_terms:
                if term in title_lower:
                    score += 2.0
                if term in tags_lower:
                    score += 1.5
                if term in body_lower:
                    score += 1.0
            if score > 0.0:
                scored_posts.append((score, post))

        scored_posts.sort(key=lambda item: (item[0], item[1]["created_at"]), reverse=True)
        hits = [
            {
                "post_id": int(post["id"]),
                "title": post["title"],
                "author": post["author"],
                "tags": post.get("tags") or [],
                "comment_count": int(post.get("comment_count", 0)),
                "created_at": post["created_at"],
                "score": round(score, 4),
                "vector_score": None,
                "snippet": _build_snippet(post.get("body") or post["title"]),
            }
            for score, post in scored_posts[:top_k]
        ]
        return {
            "query": cleaned_query,
            "mode": mode,
            "tag_filter": cleaned_tag,
            "days_filter": days,
            "total_matched": len(scored_posts),
            "posts": hits,
        }

    raw_hits = search_chunks(
        query=cleaned_query,
        top_k=max(top_k * 4, 20),
        min_score=min_score,
        db_path=db_path,
        mode=mode,
    )

    best_by_post: dict[int, dict[str, Any]] = {}
    for hit in raw_hits:
        pid = int(hit["post_id"])
        post = posts_by_id.get(pid)
        if post is None:
            continue
        if not _matches_post_filters(post, tag=cleaned_tag, cutoff=cutoff):
            continue
        existing = best_by_post.get(pid)
        if existing is None or hit["score"] > existing["score"]:
            best_by_post[pid] = {
                "post_id": pid,
                "title": post["title"],
                "author": post["author"],
                "tags": post.get("tags") or [],
                "comment_count": int(post.get("comment_count", 0)),
                "created_at": post["created_at"],
                "score": float(hit["score"]),
                "vector_score": float(hit["vector_score"]) if hit.get("vector_score") is not None else None,
                "snippet": _build_snippet(hit.get("content") or post.get("body") or post["title"]),
            }

    ranked = sorted(
        best_by_post.values(),
        key=lambda item: (item["score"], item["vector_score"] or 0.0),
        reverse=True,
    )
    return {
        "query": cleaned_query,
        "mode": mode,
        "tag_filter": cleaned_tag,
        "days_filter": days,
        "total_matched": len(ranked),
        "posts": ranked[:top_k],
    }


def _is_insufficient_evidence(answer: str) -> bool:
    return any(marker in answer for marker in INSUFFICIENT_EVIDENCE_MARKERS)


def ask_rag(
    question: str,
    top_k: int = DEFAULT_TOP_K,
    min_score: float | None = None,
    db_path: Path | None = None,
    mode: SearchMode = "hybrid",
) -> dict[str, Any]:
    """Answer a question using Top-k retrieved board chunks with source citations."""
    hits = search_chunks(
        query=question,
        top_k=top_k,
        min_score=min_score,
        db_path=db_path,
        mode=mode,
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
    parser = argparse.ArgumentParser(description="Hybrid Gemini RAG CLI for AI Board Assistant.")
    parser.add_argument("--ping", metavar="PROMPT", help="단순 Gemini LLM API 호출 테스트")
    parser.add_argument("--reindex", action="store_true", help="전체 게시글 RAG 인덱스 재구축")
    parser.add_argument("--ask", metavar="QUESTION", help="RAG 기반 질의응답 테스트")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="Top-k 검색 개수")
    parser.add_argument(
        "--mode",
        choices=("hybrid", "vector"),
        default="hybrid",
        help="검색 모드 (hybrid: Vector+FTS5+RRF, vector: Vector 단독)",
    )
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
        result = ask_rag(args.ask, top_k=args.top_k, mode=args.mode)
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
