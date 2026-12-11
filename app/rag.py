"""RAG: 게시글 -> 문서 -> chunk -> 로컬 임베딩(TF-IDF, 글자 2-gram + 단어) -> top-k 검색 -> Gemini 답변."""
import math
import re
import threading
from collections import Counter

import numpy as np

import db
import llm

CHUNK_SIZE = 300
CHUNK_OVERLAP = 60
TOP_K = 5
MIN_SCORE = 0.16  # 이 점수 미만이면 "근거 부족"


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


# ---------- 로컬 임베딩 ----------
# 질문마다 나오는 말이라 검색 점수만 부풀리는 2-gram
STOP = set("방법 궁금 나요 있나 어떻 떻게 하는 무엇 합니 니다 습니 해서 하고 에서 인가 가요 정확 확히 는데 되나 해도 이유 언제 하면 리고".split())


def tokens(text):
    text = text.lower()
    words = re.findall(r"[a-z0-9]+|[가-힣]+", text)
    grams = [w[i:i + 2] for w in words if re.match(r"[가-힣]", w) for i in range(len(w) - 1)]
    return [t for t in words + grams if t not in STOP]


class Index:
    """shortcut: 전체 재계산 TF-IDF, 글이 수천 개를 넘으면 실제 임베딩 모델 + 벡터 DB로 교체."""

    def __init__(self, posts):
        self.chunks = [(p["id"], p["title"], c) for p in posts for c in post_to_chunks(p)]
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

    def search(self, query, k=TOP_K):
        if not self.chunks:
            return []
        scores = self.matrix @ self.embed(query)
        order = np.argsort(-scores)[:k]
        return [{"post_id": self.chunks[i][0], "title": self.chunks[i][1],
                 "chunk": self.chunks[i][2], "score": round(float(scores[i]), 3)} for i in order]


_index = None
_lock = threading.Lock()


def rebuild():
    global _index
    with _lock:
        _index = Index(db.all_posts_full())


def index():
    if _index is None:
        rebuild()
    return _index


def search_posts(query, k=TOP_K, exclude_ids=()):
    """chunk top-k를 게시글 단위로 묶는다 (게시글 점수 = 가장 높은 chunk 점수)."""
    best = {}
    for hit in index().search(query, k * 3):
        if hit["post_id"] in exclude_ids:
            continue
        cur = best.get(hit["post_id"])
        if cur is None:
            best[hit["post_id"]] = {**hit, "chunks": [hit["chunk"]]}
        else:
            cur["chunks"].append(hit["chunk"])
    return sorted(best.values(), key=lambda h: -h["score"])[:k]


# ---------- 답변 ----------
SYSTEM = """너는 개발 학습 게시판의 AI 도우미다.
반드시 아래 <context>의 게시글 내용만 근거로 한국어로 답한다.
- 문장마다 근거가 된 게시글을 [#id] 형식으로 표시한다.
- context에 답이 없으면 지어내지 말고 "게시판에 관련 근거가 부족합니다"라고 답한다.
- 5~8문장 이내로 간결하게."""


def ask(question, k=TOP_K):
    hits = search_posts(question, k)
    relevant = [h for h in hits if h["score"] >= MIN_SCORE]
    sources = [{"id": h["post_id"], "title": h["title"], "score": h["score"]} for h in relevant]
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
