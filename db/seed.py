"""스키마 재생성 + seed 적재 (설계 §5.4). 실행: python -m db.seed

임베딩은 여기서 만들지 않는다. API 키가 없어도 seed를 넣을 수 있어야 하기 때문이다(임베딩은 python -m ai.rag --reindex).
"""
# --- 풀이: 임베딩(벡터 만들기)은 외부 API를 불러야 한다. seed는 키 없이도 돌아야 해서 글만 넣고, 벡터는 python -m ai.rag --reindex로 따로 만든다.
import json
from datetime import datetime, timedelta

import config
from db import database

# seed 원본: 글 60개짜리 JSON 목록 (날짜는 days_ago = 며칠 전)
DEFAULT_PATH = config.ROOT / "data" / "seed_posts.json"


# 역할: 테이블을 새로 만들고 JSON의 글·댓글·태그를 넣은 뒤, 개수를 검사하고 {글, 최근 7일 글, 댓글, 태그} 개수를 돌려준다.
def load_seed(path=DEFAULT_PATH, now=None):
    """몇 번을 실행해도 결과가 같다(멱등). 테이블을 새로 만들어 번호가 1부터 다시 매겨지므로 seed의 세 번째 글이 항상 3번이다."""
    # --- 풀이: '멱등' = 여러 번 실행해도 결과가 같다. 매번 테이블을 지우고 다시 만들기 때문에 글 번호도 매번 1부터 같은 순서로 붙는다.
    now = now or datetime.now(database.SEOUL)
    # now: 기준 시각. 테스트가 시각을 고정하려고 넘기고, 평소에는 지금 시각
    posts = json.loads(open(path, encoding="utf-8").read())
    database.drop_all()
    database.init_schema()
    # JSON 순서대로 넣는다 → 첫 글이 1번, 두 번째 글이 2번
    for p in posts:
        day = now - timedelta(days=p["days_ago"])
        # days_ago일 전 날짜 (시각은 아래에서 hour시 정각으로 맞춘다)
        # min: days_ago 0인 글이 아침 일찍 적재될 때 미래 시각이 되지 않게 하기 위함
        created = min(day.replace(hour=p.get("hour", 12), minute=0, second=0, microsecond=0), now)
        post_id = database.create_post(p["title"], p["body"], p["author"], p["tags"], database.now_iso(created))
        for c in p.get("comments", []):
            # 댓글 시각 = 글 시각 + after_minutes분 (댓글이 글보다 앞서는 일을 막기 위함)
            database.add_comment(post_id, c["author"], c["body"],
                                 database.now_iso(min(created + timedelta(minutes=c.get("after_minutes", 30)), now)))
    # 아래는 적재 검사: JSON과 DB가 서로 맞는지 확인한다
    total = database.count("posts")
    recent_expected = sum(1 for p in posts if p["days_ago"] < 7)
    recent = len(database.list_posts(days=7, limit=1000, now=now))
    if total < 30:
        raise RuntimeError(f"seed 게시글이 {total}개다 (30개 이상 필요)")
    if recent != recent_expected:
    # --- 풀이: DB의 '최근 7일' 조회 결과와 JSON에서 센 개수가 다르면 날짜 계산이나 조회 조건 중 하나가 틀렸다는 뜻이다.
        raise RuntimeError(f"최근 7일 글이 {recent}개로 seed의 days_ago < 7 개수({recent_expected})와 다르다")
    return {"posts": total, "recent_7_days": recent, "comments": database.count("comments"), "tags": database.count("tags")}


if __name__ == "__main__":
    print(load_seed())
