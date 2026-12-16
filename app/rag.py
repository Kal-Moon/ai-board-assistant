"""RAG: 게시글 -> 문서 -> chunk -> 벡터 -> top-k 검색 -> Gemini 답변.

벡터는 Gemini 의미 임베딩을 쓰고, 키가 없거나 호출이 실패하면 로컬 TF-IDF(글자 2-gram + 단어)로 대신한다.
"""
import hashlib
import math
import re
import sys
import threading
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache
from html import escape

import numpy as np

import db
import llm

CHUNK_SIZE = 300
CHUNK_OVERLAP = 60
TOP_K = 5
CHUNKS_PER_POST = 20  # 본문 최대 길이(5000자)의 글도 거의 다 들어가고, 댓글이 아주 많은 글이 context를 다 차지하지는 않게
EMBED_NOW = 90  # 한 번에 새로 임베딩할 최대 chunk 수 (무료 한도가 분당 100개). 더 많으면 app/embed_posts.py로 나눠서 한다
RECENT_DAYS = 7  # 벡터 없는 글이 많이 밀려 있어도, 이 기간에 쓰거나 고치거나 댓글이 달린 글은 검색할 때 바로 임베딩한다
# 두 방식은 점수 단위가 달라서 기준도 따로 둔다. min: 미만이면 "근거 부족", possible/high: 중복 글 판정,
# related: 비슷한 글 추천 (글끼리 비교하면 질문과 비교할 때보다 점수가 전체적으로 높다)
# embedding min은 글 1만 개(임베딩 12%)에서 질문 86개로 다시 맞춤 (2026-12-16, README 7절). 임베딩이 다 차면 다시 잰다
LIMITS = {"embedding": {"min": 0.68, "possible": 0.72, "high": 0.78, "related": 0.81},
          "tfidf": {"min": 0.16, "possible": 0.2, "high": 0.35, "related": 0.1}}
# 임베딩 검색에서 통과 여부는 임베딩 점수로만 정하고, 순서만 임베딩 + 이 값 x TF-IDF로 정한다.
# 같은 단어가 든 글이 위로 와서 상위 5개 정답 비율이 87% -> 91% (0.1~0.2 같음, 0.3부터 떨어짐. README 7절)
WORD_WEIGHT = 0.1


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


def chunk_key(chunk):
    return hashlib.sha256(f"{llm.EMBED_MODEL}\n{chunk}".encode()).hexdigest()


def embed_new(chunks):
    """chunk들을 API로 임베딩해 DB에 저장하고 {키: 벡터}를 돌려준다."""
    vectors = _unit(llm.embed(chunks, "RETRIEVAL_DOCUMENT"))
    fresh = {chunk_key(c): v.tobytes() for c, v in zip(chunks, vectors)}
    db.save_embeddings(fresh.items())
    return fresh


def forget_vectors(before, after=None):
    """글이 바뀌거나(after) 지워져서 더는 쓰지 않는 조각의 벡터를 지운다."""
    gone = set(post_to_chunks(before)) - set(post_to_chunks(after) if after else [])
    db.delete_embeddings([chunk_key(c) for c in gone])


def embed_chunks(chunks, recent):
    """DB에 저장된 벡터를 재사용하고, 새로 생긴 chunk만 API로 임베딩한다. (벡터들, 그 벡터의 chunk 번호들, 아직 벡터가 없는 chunk 수)
    새 chunk가 EMBED_NOW보다 많으면 recent가 참인 것만 만든다. 벡터가 없는 chunk는 행렬에 넣지 않고(점수 0), 검색에 나오지 않는다."""
    keys, cache = [chunk_key(c) for c in chunks], db.get_embeddings()
    new = [(c, r) for k, c, r in zip(keys, chunks, recent) if k not in cache]
    now = [c for c, r in new if r or len(new) <= EMBED_NOW][:EMBED_NOW]
    if now:
        cache.update(embed_new(now))
        new = new[len(now):]  # 남은 개수만 쓴다
    if new:
        print(f"[rag] chunk {len(new)}개는 아직 임베딩 전이라 검색에서 빠집니다: python app/embed_posts.py", file=sys.stderr)
        if len(new) == len(chunks):
            raise llm.LLMError("임베딩한 글이 하나도 없습니다")
    # 0 벡터 줄을 두면 임베딩이 12%만 찬 지금 행렬이 123MB, 빼면 15MB (README 7절)
    rows = np.array([i for i, k in enumerate(keys) if k in cache], dtype=np.int64)
    return np.array([np.frombuffer(cache[keys[i]], dtype=np.float32) for i in rows]), rows, len(new)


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


def _weigh(counts, idf):
    """{토큰: 횟수} -> 길이가 1인 {토큰: TF-IDF 가중치}."""
    w = {t: (1 + math.log(c)) * idf[t] for t, c in counts.items() if t in idf}
    norm = math.sqrt(sum(x * x for x in w.values()))
    return {t: x / norm for t, x in w.items()}


class Index:
    """shortcut: 모든 chunk와 비교, 글이 수만 개를 넘으면 벡터 DB로 교체."""

    def __init__(self, posts, version=None):
        self.version = version
        self.chunks = [(p["id"], p["title"], c) for p in posts for c in post_to_chunks(p)]
        self.pids = np.array([pid for pid, _, _ in self.chunks], dtype=np.int64)
        since = str(date.today() - timedelta(days=RECENT_DAYS))
        self.recent = {p["id"] for p in posts if max([p["created_at"], p["updated_at"] or "", *(c["created_at"] for c in p["comments"])]) >= since}
        self.vectors = None  # 의미 임베딩과 TF-IDF는 처음 쓸 때 만든다
        self.missing = self.saved = 0  # 벡터가 없는 chunk 수, 읽을 때 DB에 있던 벡터 수
        self._tfidf = None

    def tfidf(self):
        """(idf, chunk별 가중치, 토큰별 [chunk 번호들, 가중치들]). 0이 대부분인 표 대신 있는 값만 저장해 메모리를 아낀다."""
        if self._tfidf is None:
            docs = [Counter(tokens(c)) for _, _, c in self.chunks]
            idf = {t: math.log((1 + len(docs)) / (1 + df)) + 1 for t, df in Counter(t for d in docs for t in d).items()}
            rows, postings = [_weigh(d, idf) for d in docs], defaultdict(lambda: ([], []))
            for i, row in enumerate(rows):
                for t, w in row.items():
                    postings[t][0].append(i)
                    postings[t][1].append(w)
            self._tfidf = idf, rows, {t: (np.array(ids), np.array(ws)) for t, (ids, ws) in postings.items()}
        return self._tfidf

    def row_scores(self, row):
        """가중치 하나와 모든 chunk의 TF-IDF 유사도."""
        postings, out = self.tfidf()[2], np.zeros(len(self.chunks))
        for t, w in row.items():
            ids, ws = postings[t]
            out[ids] += w * ws
        return out

    def word_scores(self, text):
        return self.row_scores(_weigh(Counter(tokens(text)), self.tfidf()[0]))

    def dense(self):
        # embed_posts.py가 그사이 벡터를 더 만들었으면 다시 읽는다
        if self.vectors is None or (self.missing and db.embedding_count() != self.saved):
            self.vectors, self.rows, self.missing = embed_chunks([c for _, _, c in self.chunks], [pid in self.recent for pid, _, _ in self.chunks])
            self.saved = db.embedding_count()
        return self.vectors

    def spread(self, part):
        """벡터가 있는 chunk만의 점수(dense() 줄 순서)를 모든 chunk 자리로 펼친다. 벡터가 없는 chunk는 0."""
        out = np.zeros(len(self.chunks), dtype=np.float32)
        out[self.rows] = part
        return out

    def scores(self, query):
        """모든 chunk의 점수와 쓴 방식(LIMITS의 키)."""
        try:
            return self.spread(self.dense() @ embed_query(query)), "embedding"
        except llm.LLMError as e:
            print(f"[rag] 임베딩을 쓸 수 없어 TF-IDF로 검색: {e}", file=sys.stderr)
            return self.word_scores(query), "tfidf"

    def search(self, query, level=None):
        """chunk를 점수 높은 순으로. level을 주면 그 기준(LIMITS)을 넘는 chunk가 하나라도 있는 글의 chunk만 다룬다.
        기준을 넘는 chunk는 질문마다 1만 개 중 10여 개라, 전부 다루던 tool 검색이 53ms -> 4ms (결과는 같음, README 7절)"""
        if not self.chunks:
            return []
        scores, mode = self.scores(query)
        words = self.word_scores(query) if mode == "embedding" else np.zeros(len(scores))  # 순서를 정할 때만 쓴다
        pick = np.arange(len(scores))
        if level:  # 점수는 반올림해서 기준과 비교하므로(reaches) 반올림 폭만큼 아래까지 넣는다
            pick = np.nonzero(np.isin(self.pids, self.pids[scores >= LIMITS[mode][level] - 0.0005]))[0]
        order = pick[np.argsort(-scores[pick])]
        return [{"post_id": self.chunks[i][0], "title": self.chunks[i][1], "chunk": self.chunks[i][2], "pos": int(i),
                 "score": round(float(scores[i]), 3), "words": float(words[i]), "mode": mode} for i in order]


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


def search_posts(query, k=TOP_K, level=None):
    """chunk를 게시글 단위로 묶는다 (게시글 점수 = 가장 높은 chunk 점수).
    순서: 기준(min)을 넘는 글이 먼저, 그 안에서는 점수 + WORD_WEIGHT x 글의 가장 높은 TF-IDF 점수 순.
    level을 주면 그 기준을 넘을 수 있는 글만 돌려준다 (기준 미달 글까지 필요 없는 곳에서 빠르게)."""
    best = {}
    for hit in index().search(query, level):
        cur = best.get(hit["post_id"])
        if cur is None:
            best[hit["post_id"]] = {**hit, "parts": [(hit["pos"], hit["chunk"])]}
            continue
        cur["words"] = max(cur["words"], hit["words"])
        if len(cur["parts"]) < CHUNKS_PER_POST:
            cur["parts"].append((hit["pos"], hit["chunk"]))
    # 기준을 넘는 글을 앞에 둬야 k개로 자를 때 TF-IDF 덕에 올라온 미달 글이 통과 글을 밀어내지 않는다
    top = sorted(best.values(), key=lambda h: (not reaches(h), -(h["score"] + WORD_WEIGHT * h["words"])))[:k]
    for h in top:
        h["chunks"] = [c for _, c in sorted(h.pop("parts"))]  # 점수 순이 아니라 글에 나온 순서로
    return top


def similar_posts(post_id, k=3):
    """이미 만들어 둔 벡터끼리 비교해 비슷한 글을 찾는다 (글끼리 점수 = 가장 비슷한 chunk 쌍의 점수)."""
    idx = index()
    mine = [i for i, c in enumerate(idx.chunks) if c[0] == post_id]
    if not mine:
        return []
    try:
        vectors, mode = idx.dense(), "embedding"
        own = vectors[np.isin(idx.rows, mine)]  # 이 글의 chunk 중 벡터가 있는 것
        scores = idx.spread((own @ vectors.T).max(axis=0)) if len(own) else np.zeros(len(idx.chunks))
    except llm.LLMError as e:
        print(f"[rag] 임베딩을 쓸 수 없어 TF-IDF로 비교: {e}", file=sys.stderr)
        rows, mode = idx.tfidf()[1], "tfidf"
        scores = np.max([idx.row_scores(rows[i]) for i in mine], axis=0)
    best = {}
    for (pid, title, _), s in zip(idx.chunks, scores):
        if pid != post_id and s > best.get(pid, {"score": 0})["score"]:
            best[pid] = {"id": pid, "title": title, "score": round(float(s), 3), "mode": mode}
    return sorted((h for h in best.values() if reaches(h, "related")), key=lambda h: -h["score"])[:k]


def reaches(hit, level="min"):
    return hit["score"] >= LIMITS[hit["mode"]][level]


# 기준을 넘어도 1등 점수보다 이만큼 넘게 낮으면 뺀다. 관련 글은 92% -> 91%만 잃고 통과한 글 중 정답 59% -> 76%,
# 통과 글 수가 실제 관련 글 수에 가까워짐(오차 +12 -> +1). 임베딩만 쟀고 TF-IDF는 점수 폭이 달라 쓰지 않음 (README 7절)
GAP = {"embedding": 0.05, "tfidf": None}


def relevant(hits):
    """기준(min)을 넘고 1등 점수와 GAP 이내인 글만 (순서는 그대로)."""
    if not hits:
        return []
    top, gap = max(h["score"] for h in hits), GAP[hits[0]["mode"]]
    return [h for h in hits if reaches(h) and (gap is None or h["score"] >= top - gap)]


# ---------- 답변 ----------
SYSTEM = """너는 개발 학습 게시판의 AI 도우미다.
반드시 아래 <context>의 게시글 내용만 근거로 한국어로 답한다.
- 문장마다 근거가 된 게시글을 [#id] 형식으로 표시한다. 여러 개면 [#1] [#2]처럼 따로 쓴다.
- 글을 쓴 사람과 날짜는 post 태그의 author와 date에 있다.
- context는 질문과 가까운 글 몇 개뿐이다. 어떤 기간의 글 전부나 글의 개수를 묻는 질문일 때만, 일부 글만 보고 답한다고 밝힌다.
- context에 답이 없으면 지어내지 말고 "게시판에 관련 근거가 부족합니다"라고 답한다.
- 5~8문장 이내로 간결하게."""


def _post_block(hit):
    """LLM에 넘길 글 하나. 글 내용이 <post>나 <context> 태그를 흉내 내 구분을 깨지 못하게 바꾼다."""
    p = db.get_post(hit["post_id"])
    text = re.sub(r"<(?=\s*/?\s*(?:post|context)\b)", "＜", "\n".join(hit["chunks"]), flags=re.I)
    return f'<post id="{p["id"]}" author="{escape(p["author"])}" date="{p["created_at"][:10]}">\n{text}\n</post>'


def check_citations(answer, allowed):
    """답변의 출처를 [#1] [#2] 꼴로 맞추고, LLM에 주지 않은 글 번호는 지운다. (고친 답변, 남은 번호들)"""
    kept = set()

    def fix(m):
        ids = [int(x) for x in re.findall(r"\d+", m.group())]
        good = [i for i in ids if i in allowed]
        kept.update(good)
        return " ".join(f"[#{i}]" for i in good) or "(출처 확인 안 됨)"

    return re.sub(r"\[#\d+(?:\s*,\s*#?\d+)*\]", fix, answer), kept


def ask(question, k=TOP_K):
    hits = search_posts(question, k)
    relevant = [h for h in hits if reaches(h)]
    sources = [{"id": h["post_id"], "title": h["title"], "score": h["score"], "chunks": h["chunks"]} for h in relevant]
    if not relevant:
        return {"answer": "게시판에 이 질문과 관련된 근거가 부족합니다. 새 글로 질문해 보세요.",
                "sources": [], "insufficient": True,
                "top_score": hits[0]["score"] if hits else 0}

    context = "\n\n".join(_post_block(h) for h in relevant)
    try:
        answer = llm.ask(SYSTEM, f"<context>\n{context}\n</context>\n\n오늘 날짜: {date.today()}\n질문: {question}")
        answer, cited = check_citations(answer, {h["post_id"] for h in relevant})
        mode = "llm"
        # 점수는 넘었지만 LLM이 읽어 보니 답이 없는 경우. 부족하다는 말에 읽어 본 글 번호만 붙이기도 한다
        bare = re.sub(r"\s*\[#\d+\]", "", answer).strip()
        if bare.rstrip(".") == "게시판에 관련 근거가 부족합니다" or (not cited and "근거가 부족합니다" in answer):
            return {"answer": bare, "sources": [], "insufficient": True, "mode": mode, "top_score": hits[0]["score"]}
    except llm.LLMError as e:
        answer = ("(LLM 호출 실패: " + str(e)[:120] + ")\n검색된 관련 게시글:\n" +
                  "\n".join(f"- [#{h['post_id']}] {h['title']}" for h in relevant))
        mode = "fallback"
    return {"answer": answer, "sources": sources, "insufficient": False, "mode": mode}
