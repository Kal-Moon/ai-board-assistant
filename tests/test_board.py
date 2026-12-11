"""게시판 API 4개와 화면 4개 검사. 실행: python -m unittest discover -s tests -v"""
import tempfile
import unittest
from pathlib import Path

import app
from app import database, seed
from app.main import create_app

VALID = {"title": "새 질문입니다", "body": "본문은 다섯 글자 이상", "author": "student99",
         "tags": ["#운영체제", "운영체제", "새태그"]}


class BoardTest(unittest.TestCase):
    def setUp(self):
        # 테스트는 임시 DB만 쓰고 실제 board.db는 건드리지 않는다
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, app, "DB_PATH", app.DB_PATH)
        app.DB_PATH = str(Path(tmp.name) / "test.db")
        self.seeded = seed.load_seed()
        self.client = create_app().test_client()

    def test_pages_and_static_files(self):
        for url in ("/", "/posts/new", "/posts/1", "/assistant", "/static/app.js", "/static/style.css"):
            with self.client.get(url) as r:
                self.assertEqual(r.status_code, 200, url)

    def test_list_posts(self):
        posts = self.client.get("/api/posts").get_json()["posts"]
        self.assertEqual(len(posts), self.seeded)
        self.assertEqual(set(posts[0]), {"id", "title", "author", "tags", "created_at"})
        times = [p["created_at"] for p in posts]
        self.assertEqual(times, sorted(times, reverse=True))

    def test_get_post(self):
        post = self.client.get("/api/posts/3").get_json()
        self.assertEqual(set(post), {"id", "title", "body", "author", "tags", "comments", "created_at"})
        self.assertTrue(post["comments"])
        r = self.client.get("/api/posts/9999")
        self.assertEqual((r.status_code, r.get_json()["error_code"]), (404, "NOT_FOUND"))

    def test_create_post(self):
        r = self.client.post("/api/posts", json=VALID)
        self.assertEqual(r.status_code, 201)
        post = r.get_json()["post"]
        self.assertEqual(post["tags"], ["운영체제", "새태그"])
        self.assertEqual(self.client.get("/api/posts").get_json()["posts"][0]["id"], post["id"])

    def test_create_post_validation(self):
        for field, value in (("title", " "), ("body", "짧다"), ("author", ""), ("tags", list("abcdef"))):
            r = self.client.post("/api/posts", json={**VALID, field: value})
            self.assertEqual((r.status_code, r.get_json()["field"]), (400, field))
        self.assertEqual(self.client.post("/api/posts", data="not json").status_code, 400)
        self.assertEqual(len(database.list_posts()), self.seeded)

    def test_add_comment(self):
        before = len(database.get_post(1)["comments"])
        r = self.client.post("/api/posts/1/comments", json={"author": "a", "body": "댓글"})
        self.assertEqual(r.status_code, 201)
        comments = database.get_post(1)["comments"]
        self.assertEqual((len(comments), comments[-1]["body"]), (before + 1, "댓글"))
        self.assertEqual(self.client.post("/api/posts/9999/comments", json={"author": "a", "body": "b"}).status_code, 404)
        self.assertEqual(self.client.post("/api/posts/1/comments", json={"author": "a", "body": " "}).status_code, 400)

    def test_api_errors_are_json(self):
        r = self.client.get("/api/nothing")
        self.assertEqual((r.status_code, r.get_json()["error_code"]), (404, "NOT_FOUND"))
        r = self.client.post("/api/posts", data="x" * (app.MAX_CONTENT_LENGTH + 1), content_type="application/json")
        self.assertEqual((r.status_code, r.get_json()["error_code"]), (413, "PAYLOAD_TOO_LARGE"))


if __name__ == "__main__":
    unittest.main()
