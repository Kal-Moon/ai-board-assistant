from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed_database


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_board.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    seed_database(db_path=db_file)
    with TestClient(app) as test_client:
        yield test_client, db_file


def test_seed_is_idempotent(client):
    _, db_file = client
    second_run = seed_database(db_path=db_file)
    assert second_run["inserted_posts"] == 0
    assert second_run["total_posts"] >= 30


def test_list_and_detail_posts(client):
    test_client, _ = client

    res = test_client.get("/api/posts")
    assert res.status_code == 200
    posts = res.json()
    assert len(posts) >= 30

    first_id = posts[0]["id"]
    detail_res = test_client.get(f"/api/posts/{first_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["id"] == first_id
    assert isinstance(detail["tags"], list)
    assert isinstance(detail["comments"], list)


def test_create_post_and_comment(client):
    test_client, _ = client

    create_res = test_client.post(
        "/api/posts",
        json={
            "title": "테스트 게시글",
            "body": "FastAPI와 SQLite 연동 테스트 본문입니다.",
            "author": "sk",
            "tags": ["FastAPI", "SQLite", "FastAPI"],
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["title"] == "테스트 게시글"
    assert created["tags"] == ["FastAPI", "SQLite"]
    assert created["comments"] == []

    post_id = created["id"]
    comment_res = test_client.post(
        f"/api/posts/{post_id}/comments",
        json={"author": "테스터", "body": "첫 번째 댓글입니다."},
    )
    assert comment_res.status_code == 201
    comment = comment_res.json()
    assert comment["author"] == "테스터"

    detail_res = test_client.get(f"/api/posts/{post_id}")
    assert detail_res.status_code == 200
    assert len(detail_res.json()["comments"]) == 1


def test_create_post_with_empty_body_and_tags(client):
    test_client, _ = client

    res = test_client.post(
        "/api/posts",
        json={"title": "제목만 있는 글", "author": "sk", "body": "", "tags": []},
    )
    assert res.status_code == 201
    created = res.json()
    assert created["title"] == "제목만 있는 글"
    assert created["body"] == ""
    assert created["tags"] == []


def test_update_and_delete_post(client):
    test_client, _ = client

    created = test_client.post(
        "/api/posts",
        json={"title": "원래 제목", "body": "원래 본문", "author": "sk", "tags": ["초기"]},
    ).json()
    post_id = created["id"]

    update_res = test_client.put(
        f"/api/posts/{post_id}",
        json={"title": "수정된 제목", "body": "", "tags": ["수정", "테스트"]},
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["title"] == "수정된 제목"
    assert updated["body"] == ""
    assert updated["tags"] == ["수정", "테스트"]

    delete_res = test_client.delete(f"/api/posts/{post_id}")
    assert delete_res.status_code == 204
    assert test_client.get(f"/api/posts/{post_id}").status_code == 404
    assert test_client.delete(f"/api/posts/{post_id}").status_code == 404
    assert (
        test_client.put(
            f"/api/posts/{post_id}",
            json={"title": "없는 글 수정", "body": "", "tags": []},
        ).status_code
        == 404
    )


def test_not_found_and_validation_errors(client):
    test_client, _ = client

    assert test_client.get("/api/posts/99999").status_code == 404
    assert (
        test_client.post(
            "/api/posts/99999/comments",
            json={"author": "sk", "body": "없는 글 댓글"},
        ).status_code
        == 404
    )
    assert (
        test_client.post(
            "/api/posts",
            json={"title": "   ", "body": "본문", "author": "sk"},
        ).status_code
        == 422
    )


def test_static_ui_served(client):
    test_client, _ = client
    res = test_client.get("/")
    assert res.status_code == 200
    assert "AI Board Assistant" in res.text
    assert 'id="ai-widget"' in res.text
    assert test_client.get("/static/style.css").status_code == 200
    assert test_client.get("/static/app.js").status_code == 200
