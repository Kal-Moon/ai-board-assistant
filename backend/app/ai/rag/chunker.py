"""글 → 임베딩할 청크 목록

조정 가능한 값 (.env 또는 함수 인자로 덮어쓰기)
- CHUNK_SIZE    : 청크 최대 글자 수 (기본 800)
- CHUNK_OVERLAP : 이어지는 청크끼리 겹치는 글자 수 (기본 100)
- CHUNK_MODE    : "split"  → 질문 청크(제목+태그+본문)와 답변 청크(채택 답변+댓글)를 따로
                  "single" → 질문과 답변을 한 문서로 합쳐서 자름

설정을 바꿨을 때 결과 미리보기 (DB 없이 시드 JSON 으로):
    python -m app.ai.rag.chunker --size 300 --overlap 50 --mode split --show 3
"""
from app.config import Config

# 긴 텍스트를 자를 때 경계로 쓸 구분자 (앞에 있을수록 우선)
SEPARATORS = ["\n\n", "\n", ". ", "? ", "! ", "다. ", " "]

MODES = ("split", "single")


# ---------- 글 → 텍스트 ----------

def _tag_names(post) -> list[str]:
    return [t.name for t in post.tags]


def build_question_text(post) -> str:
    """질문 부분: 제목 + 태그 + 본문"""
    lines = [f"제목: {post.title}"]
    tags = _tag_names(post)
    if tags:
        lines.append(f"태그: {', '.join(tags)}")
    lines.append(post.content)
    return "\n".join(lines)


def build_answer_text(post) -> str:
    """답변 부분: 채택 답변을 맨 앞에, 그다음 나머지 댓글과 답글. 삭제된 댓글은 제외.
    답변이 하나도 없으면 빈 문자열
    """
    top_level = [c for c in post.comments if c.parent_id is None]
    accepted = [c for c in top_level if c.comment_id == post.accepted_comment_id]
    others = [c for c in top_level if c.comment_id != post.accepted_comment_id]

    blocks = []
    for c in accepted + others:
        if not c.is_deleted:
            label = "[채택 답변]" if c.comment_id == post.accepted_comment_id else "[댓글]"
            blocks.append(f"{label} {c.content}")
        for r in c.replies:  # 부모 댓글이 삭제돼도 살아 있는 답글은 남김
            if not r.is_deleted:
                blocks.append(f"[답글] {r.content}")
    return "\n\n".join(blocks)


def build_document(post) -> str:
    """single 모드용: 질문 + 답변을 한 텍스트로"""
    answer = build_answer_text(post)
    question = build_question_text(post)
    return f"{question}\n\n{answer}" if answer else question


# ---------- 텍스트 → 청크 ----------

def _split_pieces(text: str, size: int, separators: list[str]) -> list[str]:
    """size 이하 조각들로 쪼갠다. 앞쪽 구분자부터 시도하고, 그래도 크면 다음 구분자로 다시 쪼갬"""
    if len(text) <= size:
        return [text]
    for i, sep in enumerate(separators):
        if sep not in text:
            continue
        parts = text.split(sep)
        pieces = [p + sep for p in parts[:-1]] + [parts[-1]]  # 구분자는 앞 조각 끝에 붙여 둠
        result = []
        for p in pieces:
            if not p:
                continue
            if len(p) > size:
                result.extend(_split_pieces(p, size, separators[i + 1:]))
            else:
                result.append(p)
        return result
    # 구분자가 하나도 없으면 글자 수로 강제로 자름
    return [text[j:j + size] for j in range(0, len(text), size)]


def _overlap_tail(chunk: str, overlap: int) -> str:
    """청크 끝 overlap 글자. 단어 중간에서 시작하지 않도록 첫 공백 뒤부터"""
    if overlap <= 0:
        return ""
    tail = chunk[-overlap:]
    space = tail.find(" ")
    if 0 <= space < len(tail) - 1 and len(chunk) > overlap:
        tail = tail[space + 1:]
    return tail


def split(text: str, chunk_size: int | None = None, overlap: int | None = None,
          prefix: str = "", prefix_all: bool = False) -> list[str]:
    """긴 텍스트를 chunk_size 이하 청크로 자른다. 짧으면 [text] 그대로.

    - 문단 → 줄 → 문장 → 공백 순서로 경계를 찾아 자름
    - 이어지는 청크 앞에 이전 청크 끝 overlap 글자를 붙여 문맥을 이어 줌
    - prefix(예: "제목: ...\\n")는 두 번째 청크부터 앞에 붙임 (잘린 조각도 무슨 글인지 알 수 있게)
      prefix_all=True 면 첫 청크에도 붙임. prefix 길이도 chunk_size 안에 포함해서 계산
    """
    chunk_size = chunk_size if chunk_size is not None else Config.CHUNK_SIZE
    overlap = overlap if overlap is not None else Config.CHUNK_OVERLAP
    if chunk_size <= 0:
        raise ValueError("chunk_size 는 1 이상이어야 합니다.")
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap 은 0 이상, chunk_size 미만이어야 합니다.")

    text = text.strip()
    if not text:
        return []

    body_size = chunk_size - len(prefix)
    if body_size <= overlap:
        prefix, body_size = "", chunk_size  # prefix 가 너무 길면 붙이지 않음

    if prefix_all and len(text) <= body_size:
        return [prefix + text]
    if not prefix_all and len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    current = ""
    for piece in _split_pieces(text, body_size, SEPARATORS):
        if len(current) + len(piece) <= body_size:
            current += piece
            continue
        if current:
            chunks.append(current)
        current = _overlap_tail(current, overlap) + piece
        if len(current) > body_size:  # overlap 까지 붙이면 넘치는 경우 overlap 포기
            current = piece
    if current:
        chunks.append(current)

    chunks = [c.strip() for c in chunks if c.strip()]
    if prefix_all:
        return [prefix + c for c in chunks]
    return [chunks[0]] + [prefix + c for c in chunks[1:]] if chunks else []


# ---------- 글 → 청크 + metadata (indexer 가 사용) ----------

def build_chunks(post, chunk_size: int | None = None, overlap: int | None = None,
                 mode: str | None = None) -> list[dict]:
    """글 1개 → [{"id", "text", "metadata"}]

    id 형식
    - split 모드 : post-{post_id}-q{i} (질문), post-{post_id}-a{i} (답변)
    - single 모드: post-{post_id}-{i}
    metadata: post_id, title, kind("question"|"answer"|"document"), chunk_index, tags(리스트, 태그 없으면 키 없음), has_accepted
    """
    mode = mode or Config.CHUNK_MODE
    if mode not in MODES:
        raise ValueError(f"CHUNK_MODE 는 {MODES} 중 하나여야 합니다: {mode!r}")

    title_prefix = f"제목: {post.title}\n"
    base_meta = {
        "post_id": post.post_id,
        "title": post.title,
        "has_accepted": post.accepted_comment_id is not None,
    }
    # 태그는 리스트로 저장 → 검색 때 where={"tags": {"$contains": "pintos"}} 로 필터 가능
    # Chroma 는 빈 리스트를 거부하므로 태그 없는 글은 키 자체를 뺀다
    tags = _tag_names(post)
    if tags:
        base_meta["tags"] = tags

    def make(texts: list[str], kind: str, id_mark: str) -> list[dict]:
        return [
            {
                "id": f"post-{post.post_id}-{id_mark}{i}",
                "text": text,
                "metadata": {**base_meta, "kind": kind, "chunk_index": i},
            }
            for i, text in enumerate(texts)
        ]

    if mode == "single":
        return make(split(build_document(post), chunk_size, overlap, title_prefix), "document", "")

    chunks = make(split(build_question_text(post), chunk_size, overlap, title_prefix), "question", "q")
    answer = build_answer_text(post)
    if answer:
        # 답변 청크는 첫 조각부터 제목을 붙여서 어떤 질문의 답인지 알 수 있게
        chunks += make(split(answer, chunk_size, overlap, title_prefix, prefix_all=True), "answer", "a")
    return chunks


# ---------- 미리보기: python -m app.ai.rag.chunker ----------

def _load_seed_posts(path: str) -> list:
    """시드 JSON 을 Post 모델처럼 쓸 수 있는 객체로 (DB 없이 청킹 결과 확인용)"""
    import json
    from types import SimpleNamespace as NS

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    posts, next_id = [], 1
    for post_id, p in enumerate(data["posts"], start=1):
        comments, accepted_id = [], None
        for c in p["comments"]:
            comment = NS(comment_id=next_id, parent_id=None, content=c["content"],
                         is_deleted=False, replies=[])
            next_id += 1
            if c.get("accepted"):
                accepted_id = comment.comment_id
            for r in c.get("replies", []):
                comment.replies.append(NS(comment_id=next_id, parent_id=comment.comment_id,
                                          content=r["content"], is_deleted=False, replies=[]))
                next_id += 1
            comments.append(comment)
        posts.append(NS(post_id=post_id, title=p["title"], content=p["content"],
                        tags=[NS(name=t) for t in p["tags"]],
                        comments=comments, accepted_comment_id=accepted_id))
    return posts


if __name__ == "__main__":
    import argparse
    import statistics
    from pathlib import Path

    default_seed = Path(__file__).resolve().parents[4] / "data" / "seed_posts.json"
    parser = argparse.ArgumentParser(description="청킹 설정별 결과 미리보기")
    parser.add_argument("--size", type=int, default=Config.CHUNK_SIZE)
    parser.add_argument("--overlap", type=int, default=Config.CHUNK_OVERLAP)
    parser.add_argument("--mode", choices=MODES, default=Config.CHUNK_MODE)
    parser.add_argument("--seed", default=str(default_seed))
    parser.add_argument("--show", type=int, default=2, help="청크 내용을 출력할 글 개수")
    args = parser.parse_args()

    posts = _load_seed_posts(args.seed)
    all_chunks = [build_chunks(p, args.size, args.overlap, args.mode) for p in posts]
    flat = [c for cs in all_chunks for c in cs]
    lengths = [len(c["text"]) for c in flat]

    print(f"설정: size={args.size} overlap={args.overlap} mode={args.mode}")
    print(f"글 {len(posts)}개 → 청크 {len(flat)}개 (글당 최대 {max(map(len, all_chunks))}개)")
    print(f"청크 길이: 최소 {min(lengths)} / 중앙 {int(statistics.median(lengths))} / 최대 {max(lengths)} 자")
    for kind in ("question", "answer", "document"):
        n = sum(c["metadata"]["kind"] == kind for c in flat)
        if n:
            print(f"  {kind}: {n}개")

    for cs in all_chunks[:args.show]:
        print("\n" + "=" * 60)
        for c in cs:
            print(f"--- {c['id']} ({len(c['text'])}자) {c['metadata']}")
            print(c["text"])
