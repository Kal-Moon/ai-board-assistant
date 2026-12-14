"""RAG: 게시글 -> 문서 -> chunk -> 벡터 -> top-k 검색 -> Gemini 답변.

벡터는 Gemini 의미 임베딩을 쓰고, 키가 없거나 호출이 실패하면 로컬 TF-IDF(글자 2-gram + 단어)로 대신한다.
"""
import hashlib
import math
import re
import sys
import threading
from collections import Counter
from functools import lru_cache

import numpy as np

import db
import llm

CHUNK_SIZE = 300
CHUNK_OVERLAP = 60
TOP_K = 5
CHUNKS_PER_POST = 3  # 긴 글 하나가 LLM에 넘길 context를 다 차지하지 않게
# 두 방식은 점수 단위가 달라서 기준도 따로 둔다. min: 미만이면 "근거 부족", possible/high: 중복 글 판정,
# related: 비슷한 글 추천 (글끼리 비교하면 질문과 비교할 때보다 점수가 전체적으로 높다)
LIMITS = {"embedding": {"min": 0.66, "possible": 0.72, "high": 0.78, "related": 0.81},
          "tfidf": {"min": 0.16, "possible": 0.2, "high": 0.35, "related": 0.1}}


# ---------- 문서화 / chunk ----------
def post_to_document(p):
    lines = [f"제목: {p['title']}", f"태그: {', '.join(p['tags'])}", f"본문: {p['body']}"]
    lines += [f"댓글({c['author']}): {c['body']}" for c in p.get("comments", [])]
    return "\n".join(lines)


def chunk_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    if len(text) <= size:
        return [text]
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size])
        if start + size >= len(text):
            break
        start += size - overlap
    return chunks


def post_to_chunks(p):
    head = f"[#{p['id']}] {p['title']}\n"  # 잘린 chunk에도 어떤 글인지 남도록 제목을 붙인다
    return [head + c for c in chunk_text(post_to_document(p))]


# ---------- 의미 임베딩 (Gemini) ----------
def _unit(vectors):
    m = np.array(vectors, dtype=np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def embed_chunks(chunks):
    """DB에 저장된 벡터를 재사용하고, 새로 생긴 chunk만 API로 임베딩한다."""
    keys = [hashlib.sha256(f"{llm.EMBED_MODEL}\n{c}".encode()).hexdigest() for c in chunks]
    cache = db.get_embeddings()
    new = [(k, c) for k, c in zip(keys, chunks) if k not in cache]
    if new:
        vectors = _unit(llm.embed([c for _, c in new], "RETRIEVAL_DOCUMENT"))
        fresh = {k: v.tobytes() for (k, _), v in zip(new, vectors)}
        db.save_embeddings(fresh.items())
        cache.update(fresh)
    return np.array([np.frombuffer(cache[k], dtype=np.float32) for k in keys])


@lru_cache(maxsize=256)  # 같은 글로 중복 확인과 태그 추천을 잇따라 부를 때 API를 한 번만 쓴다
def embed_query(text):
    return _unit(llm.embed([text], "RETRIEVAL_QUERY"))[0]


# ---------- 로컬 TF-IDF ----------
# 질문마다 나오는 말이라 검색 점수만 부풀리는 2-gram
STOP = set("방법 궁금 나요 있나 어떻 떻게 하는 무엇 합니 니다 습니 해서 하고 에서 인가 가요 정확 확히 는데 되나 해도 이유 언제 하면 리고".split())


def tokens(text):
    text = text.lower()
    words = re.findall(r"[a-z0-9]+|[가-힣]+", text)
    grams = [w[i:i + 2] for w in words if re.match(r"[가-힣]", w) for i in range(len(w) - 1)]
    return [t for t in words + grams if t not in STOP]


class Index:
    """shortcut: 모든 chunk와 비교, 글이 수천 개를 넘으면 벡터 DB로 교체."""

    def __init__(self, posts, version=None):
        self.version = version
        self.chunks = [(p["id"], p["title"], c) for p in posts for c in post_to_chunks(p)]
        self.vectors = None  # 의미 임베딩은 첫 검색 때 만든다
        docs = [Counter(tokens(c)) for _, _, c in self.chunks]
        df = Counter(t for d in docs for t in d)
        self.vocab = {t: i for i, t in enumerate(df)}
        n = len(docs)
        self.idf = np.array([math.log((1 + n) / (1 + df[t])) + 1 for t in self.vocab])
        self.matrix = np.vstack([self.embed_counts(d) for d in docs]) if docs else np.zeros((0, 0))

    def embed_counts(self, counts):
        v = np.zeros(len(self.vocab))
        for t, c in counts.items():
            if t in self.vocab:
                v[self.vocab[t]] = 1 + math.log(c)
        v *= self.idf
        norm = np.linalg.norm(v)
        return v / norm if norm else v

    def embed(self, text):
        return self.embed_counts(Counter(tokens(text)))

    def dense(self):
        if self.vectors is None:
            self.vectors = embed_chunks([c for _, _, c in self.chunks])
        return self.vectors

    def scores(self, query):
        """모든 chunk의 점수와 쓴 방식(LIMITS의 키)."""
        try:
            return self.dense() @ embed_query(query), "embedding"
        except llm.LLMError as e:
            print(f"[rag] 임베딩을 쓸 수 없어 TF-IDF로 검색: {e}", file=sys.stderr)
            return self.matrix @ self.embed(query), "tfidf"

    def search(self, query):
        """모든 chunk를 점수 높은 순으로."""
        if not self.chunks:
            return []
        scores, mode = self.scores(query)
        order = np.argsort(-scores)
        return [{"post_id": self.chunks[i][0], "title": self.chunks[i][1],
                 "chunk": self.chunks[i][2], "score": round(float(scores[i]), 3), "mode": mode} for i in order]


_index = None
_lock = threading.Lock()


def rebuild():
    global _index
    with _lock:
        version = db.content_version()  # 글보다 먼저 읽어야, 읽는 사이 추가된 글을 다음 검색에서 알아챈다
        _index = Index(db.all_posts_full(), version)


def index():
    if _index is None or _index.version != db.content_version():
        rebuild()
    return _index


def search_posts(query, k=TOP_K):
    """chunk를 게시글 단위로 묶는다 (게시글 점수 = 가장 높은 chunk 점수)."""
    best = {}
    for hit in index().search(query):
        cur = best.get(hit["post_id"])
        if cur is None:
            best[hit["post_id"]] = {**hit, "chunks": [hit["chunk"]]}
        elif len(cur["chunks"]) < CHUNKS_PER_POST:
            cur["chunks"].append(hit["chunk"])
    return sorted(best.values(), key=lambda h: -h["score"])[:k]


def similar_posts(post_id, k=3):
    """이미 만들어 둔 벡터끼리 비교해 비슷한 글을 찾는다 (글끼리 점수 = 가장 비슷한 chunk 쌍의 점수)."""
    idx = index()
    try:
        vectors, mode = idx.dense(), "embedding"
    except llm.LLMError as e:
        print(f"[rag] 임베딩을 쓸 수 없어 TF-IDF로 비교: {e}", file=sys.stderr)
        vectors, mode = idx.matrix, "tfidf"
    mine = [i for i, c in enumerate(idx.chunks) if c[0] == post_id]
    if not mine:
        return []
    best = {}
    for (pid, title, _), s in zip(idx.chunks, (vectors[mine] @ vectors.T).max(axis=0)):
        if pid != post_id and s > best.get(pid, {"score": 0})["score"]:
            best[pid] = {"id": pid, "title": title, "score": round(float(s), 3), "mode": mode}
    return sorted((h for h in best.values() if reaches(h, "related")), key=lambda h: -h["score"])[:k]


def reaches(hit, level="min"):
    return hit["score"] >= LIMITS[hit["mode"]][level]


# ---------- 답변 ----------
SYSTEM = """너는 개발 학습 게시판의 AI 도우미다.
반드시 아래 <context>의 게시글 내용만 근거로 한국어로 답한다.
- 문장마다 근거가 된 게시글을 [#id] 형식으로 표시한다.
- context에 답이 없으면 지어내지 말고 "게시판에 관련 근거가 부족합니다"라고 답한다.
- 5~8문장 이내로 간결하게."""


def ask(question, k=TOP_K):
    hits = search_posts(question, k)
    relevant = [h for h in hits if reaches(h)]
    sources = [{"id": h["post_id"], "title": h["title"], "score": h["score"], "chunks": h["chunks"]} for h in relevant]
    if not relevant:
        return {"answer": "게시판에 이 질문과 관련된 근거가 부족합니다. 새 글로 질문해 보세요.",
                "sources": [], "insufficient": True,
                "top_score": hits[0]["score"] if hits else 0}

    context = "\n\n".join(f"<post id=\"{h['post_id']}\">\n" + "\n".join(h["chunks"]) + "\n</post>"
                          for h in relevant)
    try:
        answer = llm.ask(SYSTEM, f"<context>\n{context}\n</context>\n\n질문: {question}")
        mode = "llm"
    except llm.LLMError as e:
        answer = ("(LLM 호출 실패: " + str(e)[:120] + ")\n검색된 관련 게시글:\n" +
                  "\n".join(f"- [#{h['post_id']}] {h['title']}" for h in relevant))
        mode = "fallback"
    return {"answer": answer, "sources": sources, "insufficient": False, "mode": mode}
