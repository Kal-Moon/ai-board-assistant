import pytest

from rag import split_text
from rag import build_chunks, post_to_documents

SIZE, OVERLAP = 500, 80


def make_post(body, comments=()):
    return {
        "id": 7,
        "title": "문맥 교환 비용 질문",
        "body": body,
        "author": "student01",
        "tags": ["OS", "thread"],
        "comments": [
            {"id": index, "author": author, "body": text, "created_at": "2026-12-08T11:00:00"}
            for index, (author, text) in enumerate(comments, start=1)
        ],
        "created_at": "2026-12-08T10:00:00",
    }


def test_short_text_is_one_chunk():
    assert split_text("짧은 본문입니다.", SIZE, OVERLAP) == ["짧은 본문입니다."]


def test_empty_text_has_no_chunks():
    assert split_text("  \n\n ", SIZE, OVERLAP) == []


def test_long_text_is_split_on_paragraphs_with_overlap():
    paragraphs = [f"{number}번 문단 " + "가" * 190 for number in range(1, 6)]
    chunks = split_text("\n\n".join(paragraphs), SIZE, OVERLAP)

    assert len(chunks) == 3
    assert chunks[0] == f"{paragraphs[0]}\n\n{paragraphs[1]}"
    for previous, current in zip(chunks, chunks[1:]):
        assert current.startswith(previous[-OVERLAP:])
    assert all(len(chunk) <= SIZE + OVERLAP + 1 for chunk in chunks)
    for paragraph in paragraphs:
        assert any(paragraph in chunk for chunk in chunks)


def test_long_paragraph_is_split_between_sentences():
    sentences = [f"{number}번째 문장은 스레드와 프로세스의 차이를 설명합니다." for number in range(1, 41)]
    chunks = split_text(" ".join(sentences), SIZE, 0)

    assert len(chunks) > 1
    assert all(len(chunk) <= SIZE for chunk in chunks)
    assert all(chunk.endswith("설명합니다.") for chunk in chunks)
    assert " ".join(chunks) == " ".join(sentences)


def test_sentence_longer_than_size_is_cut_by_length():
    chunks = split_text("가" * 1200, SIZE, 0)
    assert [len(chunk) for chunk in chunks] == [500, 500, 200]


@pytest.mark.parametrize("size, overlap", [(0, 0), (100, 100), (100, -1)])
def test_invalid_size_or_overlap(size, overlap):
    with pytest.raises(ValueError):
        split_text("본문", size, overlap)


def test_post_becomes_body_and_comments_documents():
    post = make_post("본문입니다.", [("mentor01", "TLB를 비웁니다."), ("student02", "감사합니다.")])
    documents = post_to_documents(post)

    assert [document["chunk_type"] for document in documents] == ["body", "comments"]
    assert documents[1]["text"] == "mentor01: TLB를 비웁니다.\n\nstudent02: 감사합니다."


def test_post_without_comments_has_only_body_document():
    assert [document["chunk_type"] for document in post_to_documents(make_post("본문입니다."))] == ["body"]


def test_build_chunks_adds_prefix_ids_and_metadata():
    post = make_post("\n\n".join("문단 " + "나" * 300 for _ in range(3)), [("mentor01", "댓글입니다.")])
    chunks = build_chunks(post)

    assert [chunk["id"] for chunk in chunks] == ["post-7-body-0", "post-7-body-1", "post-7-body-2", "post-7-comments-0"]
    assert all(chunk["text"].startswith("[제목] 문맥 교환 비용 질문 [태그] OS, thread") for chunk in chunks)
    assert chunks[0]["metadata"] == {
        "post_id": 7,
        "chunk_type": "body",
        "chunk_index": 0,
        "title": "문맥 교환 비용 질문",
        "tags": "OS,thread",
        "created_at": "2026-12-08T10:00:00",
    }
    assert chunks[-1]["metadata"]["chunk_type"] == "comments"
    assert "mentor01: 댓글입니다." in chunks[-1]["text"]
