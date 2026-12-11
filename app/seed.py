"""표를 새로 만들고 data/seed_posts.json을 넣는다. 실행: python -m app.seed (기존 글은 지워진다)"""
import json
from datetime import datetime, timedelta

import app
from app import database


def load_seed(path=app.ROOT / "data" / "seed_posts.json"):
    posts = json.loads(path.read_text(encoding="utf-8"))
    database.drop_all()
    database.init_schema()
    now = datetime.now(database.SEOUL)
    for p in posts:
        day = now - timedelta(days=p["days_ago"])
        created = min(day.replace(hour=p.get("hour", 12), minute=0, second=0, microsecond=0), now)  # 미래 시각 방지
        post_id = database.create_post(p["title"], p["body"], p["author"], p["tags"], database.now_iso(created))
        for c in p.get("comments", []):
            at = min(created + timedelta(minutes=c.get("after_minutes", 30)), now)
            database.add_comment(post_id, c["author"], c["body"], database.now_iso(at))
    return len(posts)


if __name__ == "__main__":
    print(f"글 {load_seed()}개를 넣었습니다")
