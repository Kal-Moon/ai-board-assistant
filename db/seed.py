"""스키마 재생성 + seed 적재 (설계 §5.4). 실행: python -m db.seed

임베딩은 여기서 만들지 않는다. API 키가 없어도 seed를 넣을 수 있어야 하기 때문이다(임베딩은 python -m ai.rag --reindex).
"""
import json
from datetime import datetime, timedelta

import config
from db import database

DEFAULT_PATH = config.ROOT / "data" / "seed_posts.json"


def load_seed(path=DEFAULT_PATH, now=None):
    """몇 번을 실행해도 결과가 같다(멱등). 테이블을 새로 만들어 번호가 1부터 다시 매겨지므로 seed의 세 번째 글이 항상 3번이다."""
    now = now or datetime.now(database.SEOUL)
    posts = json.loads(open(path, encoding="utf-8").read())
    database.drop_all()
    database.init_schema()
    for p in posts:
        day = now - timedelta(days=p["days_ago"])
        # min: days_ago 0인 글이 아침 일찍 적재될 때 미래 시각이 되지 않게 하기 위함
        created = min(day.replace(hour=p.get("hour", 12), minute=0, second=0, microsecond=0), now)
        post_id = database.create_post(p["title"], p["body"], p["author"], p["tags"], database.now_iso(created))
        for c in p.get("comments", []):
            # 댓글 시각 = 글 시각 + after_minutes분 (댓글이 글보다 앞서는 일을 막기 위함)
            database.add_comment(post_id, c["author"], c["body"],
                                 database.now_iso(min(created + timedelta(minutes=c.get("after_minutes", 30)), now)))
    total = database.count("posts")
    recent_expected = sum(1 for p in posts if p["days_ago"] < 7)
    recent = len(database.list_posts(days=7, limit=1000, now=now))
    if total < 30:
        raise RuntimeError(f"seed 게시글이 {total}개다 (30개 이상 필요)")
    if recent != recent_expected:
        raise RuntimeError(f"최근 7일 글이 {recent}개로 seed의 days_ago < 7 개수({recent_expected})와 다르다")
    return {"posts": total, "recent_7_days": recent, "comments": database.count("comments"), "tags": database.count("tags")}


if __name__ == "__main__":
    print(load_seed())
