"""data/seed_posts.json(게시글 33개)으로 DB를 새로 만든다. 실행: python app/seed.py"""
import json
import os

import db

SEED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "seed_posts.json")


def seed():
    with open(SEED_FILE, encoding="utf-8") as f:
        posts = json.load(f)
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    db.init()
    for p in posts:
        pid = db.create_post(p["title"], p["body"], p["author"], p["tags"], p["created_at"])
        for c in p["comments"]:
            db.add_comment(pid, c["author"], c["body"], c["created_at"])
    return len(posts)


if __name__ == "__main__":
    print(f"seeded {seed()} posts -> {db.DB_PATH}")
