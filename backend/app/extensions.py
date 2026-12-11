"""확장 객체를 app 없이 먼저 만들어 둔다 → 순환 import 방지. (완성)

models/services 에서는 항상 `from app.extensions import db` 로 가져온다.
"""
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS

db = SQLAlchemy()
cors = CORS()
