import pytest


def error_code(response):
    return response.get_json()["error"]["code"]


def test_empty_list(client):
    data = client.get("/api/posts").get_json()
    assert data == {"items": [], "total": 0, "page": 1, "size": 20}


def test_create_and_get_post(client, make_post):
    created = make_post()
    assert created["id"] == 1
    assert created["tags"] == ["OS", "thread"]
    assert created["comments"] == []
    assert created["created_at"]
    assert created.pop("indexed") is True

    fetched = client.get("/api/posts/1").get_json()
    assert fetched == created


def test_create_post_trims_and_dedupes_tags(client, make_post):
    created = make_post(title="  제목  ", tags=[" OS ", "os", "", "thread"])
    assert created["title"] == "제목"
    assert created["tags"] == ["OS", "thread"]


def test_same_tag_with_different_case_is_shared(client, make_post):
    make_post(tags=["OS"])
    make_post(tags=["os"])
    data = client.get("/api/posts?tag=OS").get_json()
    assert data["total"] == 2


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "가" * 201},
        {"title": 123},
        {"body": ""},
        {"author": ""},
        {"author": "가" * 51},
        {"tags": "OS"},
        {"tags": [1, 2]},
        {"tags": ["a", "b", "c", "d", "e", "f"]},
    ],
)
def test_create_post_rejects_invalid_input(client, overrides):
    payload = {"title": "제목", "body": "본문", "author": "student01", "tags": [], **overrides}
    response = client.post("/api/posts", json=payload)
    assert response.status_code == 400
    assert error_code(response) == "INVALID_INPUT"
    assert client.get("/api/posts").get_json()["total"] == 0


def test_create_post_requires_json_object(client):
    response = client.post("/api/posts", data="제목", content_type="text/plain")
    assert response.status_code == 400
    assert error_code(response) == "INVALID_INPUT"

    response = client.post("/api/posts", json=["제목"])
    assert response.status_code == 400


def test_get_missing_post_returns_404(client):
    response = client.get("/api/posts/999")
    assert response.status_code == 404
    assert error_code(response) == "NOT_FOUND"


def test_unknown_api_path_returns_json_404(client):
    response = client.get("/api/nothing")
    assert response.status_code == 404
    assert error_code(response) == "NOT_FOUND"


def test_create_comment(client, make_post):
    make_post()
    response = client.post("/api/posts/1/comments", json={"author": "student02", "body": "스택이 분리됩니다."})
    assert response.status_code == 201
    comment = response.get_json()
    assert comment.pop("indexed") is True
    assert comment["id"] == 1
    assert comment["author"] == "student02"

    post = client.get("/api/posts/1").get_json()
    assert post["comments"] == [comment]

    listed = client.get("/api/posts").get_json()["items"][0]
    assert listed["comment_count"] == 1


def test_create_comment_errors(client, make_post):
    response = client.post("/api/posts/999/comments", json={"author": "a", "body": "b"})
    assert response.status_code == 404
    assert error_code(response) == "NOT_FOUND"

    make_post()
    response = client.post("/api/posts/1/comments", json={"author": "a", "body": " "})
    assert response.status_code == 400
    assert error_code(response) == "INVALID_INPUT"


def test_list_search_and_tag_filter(client, make_post):
    make_post(title="프로세스와 스레드", body="차이", tags=["OS"])
    make_post(title="TCP handshake", body="3-way 과정", tags=["network", "TCP"])
    make_post(title="100% 이해하기", body="문맥 교환", tags=["OS"])

    by_title = client.get("/api/posts?q=스레드").get_json()
    assert [item["id"] for item in by_title["items"]] == [1]

    by_body = client.get("/api/posts?q=3-way").get_json()
    assert [item["id"] for item in by_body["items"]] == [2]

    by_tag = client.get("/api/posts?tag=OS").get_json()
    assert sorted(item["id"] for item in by_tag["items"]) == [1, 3]

    both = client.get("/api/posts?tag=OS&q=문맥").get_json()
    assert [item["id"] for item in both["items"]] == [3]

    literal_percent = client.get("/api/posts?q=%25").get_json()
    assert [item["id"] for item in literal_percent["items"]] == [3]


def test_list_pagination_newest_first(client, make_post):
    for number in range(1, 6):
        make_post(title=f"글 {number}")

    first = client.get("/api/posts?size=2").get_json()
    assert first["total"] == 5
    assert [item["id"] for item in first["items"]] == [5, 4]

    last = client.get("/api/posts?size=2&page=3").get_json()
    assert [item["id"] for item in last["items"]] == [1]


@pytest.mark.parametrize("query", ["page=0", "page=abc", "size=0", "size=101"])
def test_list_rejects_invalid_paging(client, query):
    response = client.get(f"/api/posts?{query}")
    assert response.status_code == 400
    assert error_code(response) == "INVALID_INPUT"


def test_pages_render(client, make_post):
    make_post()
    for path in ("/", "/posts/1", "/write", "/assistant"):
        assert client.get(path).status_code == 200
    assert client.get("/posts/999").status_code == 404


def test_list_sort_snippet_and_view_count(client, make_post):
    make_post(title="첫 글", body="가" * 300)
    make_post(title="둘째 글")
    client.post("/api/posts/1/comments", json={"author": "bob", "body": "댓글"})
    client.get("/posts/1")
    client.get("/posts/1")  # 같은 세션의 새로고침은 한 번만 센다.

    latest = client.get("/api/posts").get_json()["items"]
    assert [item["id"] for item in latest] == [2, 1]
    first = latest[1]
    assert len(first["snippet"]) == 140
    assert (first["comment_count"], first["view_count"]) == (1, 1)

    assert client.get("/api/posts?sort=comments").get_json()["items"][0]["id"] == 1
    assert client.get("/api/posts?sort=views").get_json()["items"][0]["id"] == 1
    assert client.get("/api/posts?sort=random").status_code == 400


def test_write_page_and_forms_need_no_login(client):
    assert client.get("/write").status_code == 200
    for path in ("/login", "/signup", "/mypage"):
        assert client.get(path).status_code == 404
