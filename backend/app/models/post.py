"""posts (post_id PK, category_id FK, author_name, password_hash,
          title, content, view_count DEFAULT 0, like_count DEFAULT 0,
          accepted_comment_id FK NULL,
          created_at, updated_at, deleted_at NULL)
"""
from app.extensions import db
from .base import TimestampMixin, SoftDeleteMixin
from .tag import post_tags  # noqa: F401  (tags relationship 에서 secondary 로 사용)


class Post(TimestampMixin, SoftDeleteMixin, db.Model):
    __tablename__ = "posts"

    post_id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.category_id"),
        nullable=False,
        index=True,
    )
    author_name = db.Column(db.String(50), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.TEXT, nullable=False)
    view_count = db.Column(db.Integer, default=0, nullable=False)
    like_count = db.Column(db.Integer, default=0, nullable=False)
    accepted_comment_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "comments.comment_id",
            use_alter=True,
            name="fk_posts_accepted_comment",
            ondelete="SET NULL"
        ),
        nullable=True
    )

    category = db.relationship("Category", back_populates="posts")
    tags = db.relationship("Tag",
                           secondary=post_tags, backref=db.backref("posts", lazy="dynamic"))
    comments = db.relationship("Comment",
                               back_populates="post",
                               foreign_keys="Comment.post_id", order_by="Comment.created_at")
    accepted_comment = db.relationship("Comment",
                                       foreign_keys=[accepted_comment_id], post_update=True)

