"""comments (comment_id PK, post_id FK, parent_id FK NULL,
             author_name, password_hash, content, like_count DEFAULT 0,
             created_at, updated_at, deleted_at NULL)
"""
from app.extensions import db
from .base import TimestampMixin, SoftDeleteMixin


class Comment(TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "comments"

    comment_id = db.Column(db.Integer, primary_key=True)

    post_id = db.Column(db.Integer, db.ForeignKey("posts.post_id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id = db.Column(db.Integer, db.ForeignKey("coomments.comment_id"), nullable=True) #대댓글
    author_name = db.Column(db.String(50), nullable=False)
    passward_hash = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False)
    like_count = db.Column(db.Integer, defalut=0, nullable=False)

    post = db.relationship("Post", back_populates="comments", foreign_keys=[post_id])
    replies = db.relationship("Commnet", backref=db.backref("parent", remote_side=[comment_id]), order_by="Comment.create_at")

    # TODO(D1): 컬럼 정의
    #   post_id       Integer, ForeignKey("posts.post_id", ondelete="CASCADE"), nullable=False, index=True
    #   parent_id     Integer, ForeignKey("comments.comment_id"), nullable=True   ← 대댓글
    #   author_name   String(50), nullable=False
    #   password_hash String(255), nullable=False
    #   content       Text, nullable=False
    #   like_count    Integer, default=0, nullable=False

    # TODO(D1): 관계 정의
    #   post = db.relationship("Post", back_populates="comments", foreign_keys=[post_id])
    #
    #   대댓글(자기 참조): remote_side 로 "parent 는 1개, replies 는 N개" 방향을 알려줌
    #   replies = db.relationship("Comment",
    #                             backref=db.backref("parent", remote_side=[comment_id]),
    #                             order_by="Comment.created_at")
