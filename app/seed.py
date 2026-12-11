"""DB를 만들고 data/posts.json의 게시글을 넣는다.

사용법:
    uv run python seed.py              # 게시글이 없을 때만 넣는다. 있으면 오류로 끝난다
    uv run python seed.py --if-empty   # 게시글이 있으면 아무것도 하지 않고 정상 종료한다
    uv run python seed.py --reset      # 기존 게시글, 댓글, 태그를 지우고 다시 넣는다
"""

import argparse
import json
import sys
from pathlib import Path

import config
import db

ROOT = Path(__file__).resolve().parent

POSTS_PATH = ROOT.parent / "data" / "posts.json"  # 저장소 규칙: 시드 데이터는 data/에 둔다
REQUIRED_FIELDS = ("title", "body", "author", "tags", "created_at", "comments")


def load_posts():
    posts = json.loads(POSTS_PATH.read_text(encoding="utf-8"))
    for index, post in enumerate(posts, start=1):
        missing = [field for field in REQUIRED_FIELDS if field not in post]
        if missing:
            raise ValueError(f"{index}번째 게시글에 {', '.join(missing)} 필드가 없습니다.")
    return posts


def clear_board(conn):
    with conn:
        for table in ("post_tags", "comments", "tags", "posts"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('posts', 'comments', 'tags')")


def main():
    parser = argparse.ArgumentParser(description="게시판 seed 데이터를 넣는다.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reset", action="store_true", help="기존 게시글을 지우고 다시 넣는다")
    group.add_argument("--if-empty", action="store_true", help="게시글이 있으면 그대로 두고 정상 종료한다")
    args = parser.parse_args()

    posts = load_posts()
    conn = db.connect()
    db.init_db(conn)

    existing = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    if existing and args.if_empty:
        return 0
    if existing and not args.reset:
        print(f"이미 게시글 {existing}개가 있습니다. 지우고 다시 넣으려면 --reset을 붙이세요.")
        return 1
    if existing:
        clear_board(conn)

    comment_count = 0
    for post in posts:
        post_id = db.create_post(
            conn, post["title"], post["body"], post["author"], post["tags"], post["created_at"]
        )
        for comment in post["comments"]:
            db.add_comment(conn, post_id, comment["author"], comment["body"], comment["created_at"])
            comment_count += 1
    conn.close()

    print(f"게시글 {len(posts)}개, 댓글 {comment_count}개를 넣었습니다. ({config.DATABASE_PATH})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
