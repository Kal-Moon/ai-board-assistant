"""DB와 seed (설계 §5, §12.1). LLM 없음."""
import json
import re

import config
from db import database, seed
from tests.fake_llm import fresh_db

SEED = json.loads(open(seed.DEFAULT_PATH, encoding="utf-8").read())


def test_seed_counts_and_recent_posts():
    fresh_db(index=False)
    assert database.count("posts") >= 30
    expected = sum(1 for p in SEED if p["days_ago"] < 7)
    assert expected >= 10
    assert len(database.list_posts(days=7, limit=1000)) == expected
    assert all(p["days_ago"] != 7 for p in SEED)  # days_ago가 7인 글은 7일 경계에 걸려 실행 시각에 따라 들어갔다 빠진다


def test_seed_required_posts():
    fresh_db(index=False)
    titles = [p["title"] for p in SEED]
    assert "프로세스와 스레드는 무엇이 다른가요?" in titles
    assert "문맥 교환(context switching) 비용은 왜 생기나요?" in titles
    assert len(database.get_post(3)["comments"]) >= 4  # 테스트 질문 3이 가리키는 토론 글
    text = json.dumps(SEED, ensure_ascii=False)
    assert "양자" not in text and "큐비트" not in text  # 테스트 질문 5-a가 근거 부족으로 끝나야 한다
    assert 15 <= database.count("tags") <= 25
    long_posts = [p for p in SEED if 1000 <= len(p["body"]) + sum(len(c["body"]) for c in p["comments"]) <= 2000]
    assert 3 <= len(long_posts) <= 5


def test_reseed_is_idempotent():
    fresh_db(index=False)
    first = (database.count("posts"), database.count("comments"), database.get_post(3)["title"])
    seed.load_seed()
    assert (database.count("posts"), database.count("comments"), database.get_post(3)["title"]) == first


def test_get_post_shape_and_comment_order():
    fresh_db(index=False)
    post = database.get_post(3)
    assert set(post) == {"id", "title", "body", "author", "tags", "comments", "created_at"}
    assert set(post["comments"][0]) == {"author", "body", "created_at"}
    times = [c["created_at"] for c in post["comments"]]
    assert times == sorted(times)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00", post["created_at"])


def test_delete_cascades_comments_and_chunks():
    fresh_db(index=True)
    assert database.chunk_count_by_post()[3] >= 1
    database.delete_post(3)
    assert database.get_post(3) is None
    assert 3 not in database.chunk_count_by_post()
    with database.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM comments WHERE post_id = 3").fetchone()[0] == 0


def test_create_post_cleans_tags():
    fresh_db(index=False)
    assert database.clean_tags([" #RAG", "rag", "임베딩"]) == ["RAG", "임베딩"]
    pid = database.create_post("태그 정리 확인", "본문 다섯 글자 이상", "tester", ["#운영체제", "운영체제", "새태그"])
    assert database.get_post(pid)["tags"] == ["운영체제", "새태그"]


def test_like_wildcards_are_escaped():
    fresh_db(index=False)
    assert database.list_posts(q="%") == []  # 이스케이프하지 않으면 모든 글이 걸린다
    assert len(database.list_posts(q="프로세스")) >= 2


def test_add_comment_to_missing_post():
    fresh_db(index=False)
    assert database.add_comment(9999, "a", "b") is None


def test_embedding_blob_round_trip():
    vec = [0.25, -1.5, 3.0]
    assert list(database.blob_to_vec(database.vec_to_blob(vec))) == vec


def test_db_path_points_to_temp():
    fresh_db(index=False)
    assert "board_test_" in config.DB_PATH  # 테스트가 실제 board.db를 지우지 않게 하는 안전장치
