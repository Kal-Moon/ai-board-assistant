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
    parent_id = db.Column(db.Integer, db.ForeignKey("comments.comment_id"), nullable=True) #대댓글
    author_name = db.Column(db.String(50), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False)
    like_count = db.Column(db.Integer, default=0, nullable=False)

    post = db.relationship("Post", back_populates="comments", foreign_keys=[post_id])
    replies = db.relationship("Comment", backref=db.backref("parent", remote_side=[comment_id]), order_by="Comment.created_at")
