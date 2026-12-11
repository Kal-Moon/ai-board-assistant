"""tags (tag_id PK, name UNIQUE)
post_tags (post_id FK, tag_id FK)  PK = (post_id, tag_id)
"""
from app.extensions import db

post_tags = db.Table(
    "post_tags",
    db.Column(
        "post_id",
        db.Integer,
        db.ForeignKey("posts.post_id", ondelete="CASCADE"),
        primary_key=True
    ),
    db.Column(
        "tag_id",
        db.Integer,
        db.ForeignKey("tags.tag_id", ondelete="CASCADE"),
        primary_key=True
    )
)

class Tag(db.Model):
    __tablename__ = "tags"

    tag_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    