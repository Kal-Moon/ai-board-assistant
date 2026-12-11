"""
categories (category_id PK, name)

"""
from app.extensions import db


class Category(db.Model):
    __tablename__ = "categories"

    category_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    
    posts = db.relationship("Post", back_populates="category", lazy="dynamic")
