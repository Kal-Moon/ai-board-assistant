"""Flask 앱: 게시판 API + RAG/Agent API + 정적 프론트."""
import os

from flask import Flask, jsonify, request

import agent
import db
import mcp_tools
import rag
import seed

PAGE_SIZE = 50

app = Flask(__name__, static_folder="static", static_url_path="")


def bad(msg, code=400):
    return jsonify({"error": msg}), code


def body_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def text(data, key, required=True, limit=5000):
    v = data.get(key, "")
    if not isinstance(v, str) or (required and not v.strip()) or len(v) > limit:
        raise ValueError(f"{key}: 1~{limit}자 문자열이 필요합니다")
    return v.strip()


@app.errorhandler(ValueError)
def value_error(e):
    return bad(str(e))


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/posts")
def list_posts():
    page = min(max(request.args.get("page", 1, type=int), 1), 1_000_000)  # 너무 큰 수는 SQLite가 다루지 못한다
    total, posts = db.page_posts(request.args.get("tag", ""), PAGE_SIZE, (page - 1) * PAGE_SIZE,
                                 hidden=request.args.get("hidden") == "1")
    return jsonify({"total": total, "page_size": PAGE_SIZE, "posts": posts, "hidden_total": db.page_posts("", 0, 0, hidden=True)[0]})


@app.get("/api/posts/<int:post_id>")
def get_post(post_id):
    p = db.get_post(post_id)
    return jsonify(p) if p else bad("게시글이 없습니다", 404)


@app.get("/api/posts/<int:post_id>/similar")
def similar_posts(post_id):
    return jsonify(rag.similar_posts(post_id)) if db.get_post(post_id) else bad("게시글이 없습니다", 404)


def post_input():
    """작성과 수정이 함께 쓰는 입력 검사. db 함수에 넘길 (title, body, author, tags)"""
    d = body_json()
    tags = d.get("tags", [])
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ValueError("tags: 문자열 배열이 필요합니다")
    return text(d, "title", limit=200), text(d, "body"), text(d, "author", limit=50), tags


@app.post("/api/posts")
def create_post():
    return jsonify(db.get_post(db.create_post(*post_input()))), 201


@app.put("/api/posts/<int:post_id>")
def update_post(post_id):
    before = db.get_post(post_id)
    if not before:
        return bad("게시글이 없습니다", 404)
    db.update_post(post_id, *post_input())
    after = db.get_post(post_id)
    rag.forget_vectors(before, after)
    return jsonify(after)


@app.delete("/api/posts/<int:post_id>")
def delete_post(post_id):
    before = db.get_post(post_id)
    if not before:
        return bad("게시글이 없습니다", 404)
    db.delete_post(post_id)
    rag.forget_vectors(before)
    return jsonify({"deleted": post_id})


@app.post("/api/posts/<int:post_id>/hidden")
def hide_post(post_id):
    hidden = body_json().get("hidden")
    if not isinstance(hidden, bool):
        raise ValueError("hidden: true 또는 false가 필요합니다")
    if not db.get_post(post_id):
        return bad("게시글이 없습니다", 404)
    db.set_hidden(post_id, hidden)
    return jsonify(db.get_post(post_id))


@app.post("/api/posts/<int:post_id>/comments")
def add_comment(post_id):
    before = db.get_post(post_id)
    if not before:
        return bad("게시글이 없습니다", 404)
    d = body_json()
    db.add_comment(post_id, text(d, "author", limit=50), text(d, "body", limit=2000))
    after = db.get_post(post_id)
    rag.forget_vectors(before, after)
    return jsonify(after), 201


@app.post("/api/posts/<int:post_id>/summary")
def summary(post_id):
    return jsonify(mcp_tools.call_tool("summarize_thread", {"post_id": post_id}))


@app.post("/api/rag/ask")
def rag_ask():
    return jsonify(rag.ask(text(body_json(), "question", limit=1000)))


@app.post("/api/agent/run")
def agent_run():
    d = body_json()
    draft = d.get("draft")
    if draft is not None:
        if not isinstance(draft, dict):
            raise ValueError("draft: {title, body} 객체가 필요합니다")
        draft = {"title": text(draft, "title", required=False, limit=200), "body": text(draft, "body", required=False)}
        if not any(draft.values()):
            raise ValueError("draft: 제목이나 본문이 필요합니다")
    req = text(d, "request", required=draft is None, limit=2000)
    post_id = d.get("post_id")
    if post_id is not None and not isinstance(post_id, int):
        raise ValueError("post_id: 정수가 필요합니다")
    return jsonify(agent.run(req, draft, post_id))


@app.get("/api/logs/<kind>")
def logs(kind):
    if kind not in ("tool", "agent"):
        return bad("kind는 tool 또는 agent", 404)
    return jsonify(db.recent_logs(f"{kind}_logs"))


if __name__ == "__main__":
    if not os.path.exists(db.DB_PATH):
        seed.seed()
    db.init()
    app.run(port=int(os.environ.get("PORT", 5000)))
