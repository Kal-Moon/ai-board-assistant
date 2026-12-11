"""모든 테이블에 공통으로 붙는 컬럼. (완성)

- 시간은 항상 UTC 로 저장 → 프론트에서 한국 시간으로 표시
- deleted_at: 실제 DELETE 대신 삭제 시각만 기록 (소프트 삭제)
  → D2 RAG 에서 "삭제된 글을 벡터 DB에서도 지우기" 판단에 사용
"""
from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class SoftDeleteMixin:
    deleted_at = db.Column(db.DateTime, nullable=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self):
        self.deleted_at = utcnow()
