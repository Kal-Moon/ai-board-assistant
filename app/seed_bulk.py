"""연습용 글을 더해 게시글을 1만 개로 늘린다. 있던 글은 그대로 두고, 이미 그만큼 있으면 아무것도 하지 않는다.

실행: python app/seed_bulk.py [총 개수, 기본 10000]
글 하나 = 서로 다른 주제의 설명 두 개(data/bulk_facts.txt). 같은 짝은 한 번만 쓰고, 작성자는 모두 '연습봇'이다.
"""
import os
import random
import sys
from datetime import datetime
from itertools import combinations

import db

FACTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "bulk_facts.txt")
FIRST_DAY, LAST_DAY = datetime(2024, 1, 1, 9), datetime(2026, 11, 19, 21)  # 원래 글(2026-11-20~)보다 앞이라 주간 리포트가 바뀌지 않는다


def load_facts():
    """[(주제, 제목, 설명)]"""
    facts, topic = [], None
    with open(FACTS_FILE, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                topic = line[3:].strip()
            elif " | " in line and not line.startswith("# "):
                title, text = line.strip().split(" | ", 1)
                facts.append((topic, title, text))
    return facts


def make_posts(n):
    pairs = [p for p in combinations(load_facts(), 2) if p[0][0] != p[1][0]]
    if n > len(pairs):
        raise SystemExit(f"만들 수 있는 글은 최대 {len(pairs)}개입니다 (요청 {n}개)")
    rng = random.Random(15)  # 다시 실행해도 같은 글이 나온다
    for i, (a, b) in enumerate(rng.sample(pairs, n)):
        yield {"title": f"{a[1]}, {b[1]}", "body": f"{a[0]}: {a[1]}\n{a[2]}\n\n{b[0]}: {b[1]}\n{b[2]}",
               "author": f"연습봇{i % 40 + 1:02}", "tags": (a[0], b[0]),
               "created_at": (FIRST_DAY + (LAST_DAY - FIRST_DAY) * i / n).isoformat(timespec="seconds")}


def fill(total=10000):
    db.init()
    with db.conn() as c:  # 한 번에 저장한다. 중간에 실패하면 하나도 남지 않는다
        missing = total - c.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        for p in make_posts(max(missing, 0)):
            pid = c.execute("INSERT INTO posts (title, body, author, created_at) VALUES (?, ?, ?, ?)",
                            (p["title"], p["body"], p["author"], p["created_at"])).lastrowid
            c.executemany("INSERT OR IGNORE INTO tags (name) VALUES (?)", [(t,) for t in p["tags"]])
            c.executemany("INSERT INTO post_tags SELECT ?, id FROM tags WHERE name = ?", [(pid, t) for t in p["tags"]])
    return max(missing, 0)


if __name__ == "__main__":
    print(f"added {fill(int(sys.argv[1]) if len(sys.argv) > 1 else 10000)} posts -> {db.DB_PATH}")
