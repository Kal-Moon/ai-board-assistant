"""시드 데이터 적재: data/seed_posts.json → MySQL → (기본) 벡터 DB 인덱싱

실행 (backend 폴더에서):
    python -m scripts.seed              # 글/댓글/채택 넣고 reindex_all 까지
    python -m scripts.seed --no-index   # MySQL 에만 넣기 (임베딩 API 안 부름)
    python -m scripts.seed --force      # 이미 글이 있어도 추가로 넣기 (중복 생김 주의)

처음부터 다시 하려면 schema.sql 을 다시 실행해서 DB 를 비운 뒤 이 스크립트를 돌리면 된다.
서비스 함수(post_service, comment_service)를 그대로 써서 입력 검증·비밀번호 해시가 실제 글쓰기와 똑같이 적용된다.
"""
import argparse
import json
from pathlib import Path

from app import create_app
from app.models import Post
from app.services import comment_service, post_service, search_sync

DEFAULT_SEED = Path(__file__).resolve().parents[2] / "data" / "seed_posts.json"


def load_seed(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def seed_posts(data: dict) -> dict:
    """JSON 내용을 서비스 함수로 넣는다 → {"posts", "comments", "replies", "accepted"} 개수"""
    password = data.get("default_password", "1234")
    counts = {"posts": 0, "comments": 0, "replies": 0, "accepted": 0}

    for p in data["posts"]:
        # 1. 글 (태그 포함)
        post = post_service.create_post(
            author_name=p["author_name"],
            password=p.get("password", password),
            title=p["title"],
            content=p["content"],
            tags=p.get("tags", []),
        )
        counts["posts"] += 1

        accepted_comment_id = None
        for c in p.get("comments", []):
            # 2. 댓글
            comment = comment_service.create_comment(
                post_id=post.post_id,
                author_name=c["author_name"],
                password=c.get("password", password),
                content=c["content"],
            )
            counts["comments"] += 1
            if c.get("accepted"):
                accepted_comment_id = comment.comment_id

            # 3. 대댓글 (1단계만 허용 → 부모는 항상 위 댓글)
            for r in c.get("replies", []):
                comment_service.create_comment(
                    post_id=post.post_id,
                    author_name=r["author_name"],
                    password=r.get("password", password),
                    content=r["content"],
                    parent_id=comment.comment_id,
                )
                counts["replies"] += 1

        # 4. 채택 (글 비밀번호로 확인)
        if accepted_comment_id is not None:
            post_service.accept_comment(post.post_id, accepted_comment_id, p.get("password", password))
            counts["accepted"] += 1

    return counts


def main():
    parser = argparse.ArgumentParser(description="시드 데이터 적재")
    parser.add_argument("--seed", type=Path, default=DEFAULT_SEED, help="시드 JSON 경로")
    parser.add_argument("--no-index", action="store_true", help="벡터 DB 인덱싱 건너뛰기")
    parser.add_argument("--force", action="store_true", help="이미 글이 있어도 추가로 넣기")
    args = parser.parse_args()

    data = load_seed(args.seed)

    with create_app().app_context():
        existing = Post.query.count()
        if existing and not args.force:
            print(f"이미 글이 {existing}개 있어서 중단합니다. (중복 방지)")
            print("  처음부터: schema.sql 다시 실행 후 재시도 / 그래도 추가: --force")
            return

        # 글/댓글/채택마다 자동 인덱싱하면 글 하나에 API 를 여러 번 부름 → 끄고 마지막에 한 번에
        search_sync.AUTO_INDEX = False
        counts = seed_posts(data)
        print(f"MySQL 적재 완료: 글 {counts['posts']}개, 댓글 {counts['comments']}개, "
              f"대댓글 {counts['replies']}개, 채택 {counts['accepted']}개")

        if args.no_index:
            print("인덱싱은 건너뜀. 나중에: python -m app.ai.rag.indexer")
            return

        # 자동 인덱싱을 꺼 뒀으므로 여기서 한 번에 인덱싱
        from app.ai.rag import indexer
        result = indexer.reindex_all()
        print(f"벡터 DB 인덱싱 완료: 글 {result['posts']}개 → 청크 {result['chunks']}개")
        if result["failed"]:
            print(f"실패한 글: {result['failed']}  (python -m app.ai.rag.indexer 로 재시도)")


if __name__ == "__main__":
    main()
