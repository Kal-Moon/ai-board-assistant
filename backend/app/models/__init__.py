"""모든 모델을 여기서 import 해야 create_app 의 `from . import models` 로 전부 로드된다. (완성)"""
from .category import Category
from .tag import Tag, post_tags
from .post import Post
from .comment import Comment

__all__ = ["Category", "Tag", "post_tags", "Post", "Comment"]
