import argparse
import json
from pathlib import Path

from app.database import (
    PROJECT_ROOT,
    create_comment,
    create_post,
    get_connection,
    init_db,
)

DEFAULT_SEED_FILE = PROJECT_ROOT / "data" / "seed_posts.json"


def seed_database(
    seed_file: Path = DEFAULT_SEED_FILE,
    db_path: Path | None = None,
    reset: bool = False,
) -> dict[str, int]:
    """Load seed posts into SQLite safely (idempotent by default)."""
    init_db(db_path=db_path)

    with get_connection(db_path) as conn:
        if reset:
            conn.executescript(
                """
                DELETE FROM post_chunks_fts;
                DELETE FROM post_chunks;
                DELETE FROM post_tags;
                DELETE FROM comments;
                DELETE FROM posts;
                DELETE FROM tags;
                DELETE FROM sqlite_sequence WHERE name IN ('posts', 'comments', 'tags', 'post_chunks');
                """
            )
        existing_posts = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]

    if existing_posts > 0 and not reset:
        return {"inserted_posts": 0, "inserted_comments": 0, "total_posts": existing_posts}

    seed_items = json.loads(seed_file.read_text(encoding="utf-8"))
    inserted_posts = 0
    inserted_comments = 0

    for item in seed_items:
        post = create_post(
            title=item["title"],
            body=item["body"],
            author=item["author"],
            tags=item.get("tags", []),
            created_at=item.get("created_at"),
            db_path=db_path,
        )
        inserted_posts += 1

        for comment in item.get("comments", []):
            create_comment(
                post_id=post["id"],
                author=comment["author"],
                body=comment["body"],
                created_at=comment.get("created_at"),
                db_path=db_path,
            )
            inserted_comments += 1

    return {
        "inserted_posts": inserted_posts,
        "inserted_comments": inserted_comments,
        "total_posts": inserted_posts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed SQLite database with sample board posts.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing data before inserting seed posts.",
    )
    args = parser.parse_args()

    result = seed_database(reset=args.reset)
    if result["inserted_posts"] == 0:
        print(
            f"[seed] 이미 {result['total_posts']}개의 게시글이 존재하여 중복 적재를 건너뛰었습니다. "
            "(초기화하려면 --reset 옵션 사용)"
        )
    else:
        print(
            f"[seed] 게시글 {result['inserted_posts']}개, "
            f"댓글 {result['inserted_comments']}개 적재 완료."
        )


if __name__ == "__main__":
    main()
