"""화면과 API 주소. 화면 데이터 대부분은 화면의 JS가 /api/에서 받아 그린다."""

from flask import Blueprint, abort, current_app, g, jsonify, render_template, request, session

import agent
import db
import llm
import rag
from tools import call_tool


# --- 공통 ---

TOOL_ERROR_STATUS = {
    "INVALID_INPUT": 400,
    "NOT_FOUND": 404,
    "LLM_ERROR": 502,
    "INDEX_NOT_READY": 503,
}


class ApiError(Exception):
    def __init__(self, code, message, status):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def get_db():
    if "db" not in g:
        g.db = db.connect(current_app.config["DATABASE_PATH"])
    return g.db


def invalid(message):
    return ApiError("INVALID_INPUT", message, 400)


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise invalid("JSON 객체 형식의 요청 본문이 필요합니다.")
    return data


def tool_data(result):
    """registry 응답에서 data를 꺼낸다. 실패 응답이면 같은 코드의 API 오류로 바꾼다."""
    if result["ok"]:
        return result["data"]
    error = result["error"]
    raise ApiError(error["code"], error["message"], TOOL_ERROR_STATUS.get(error["code"], 500))


# --- HTML 화면 ---

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def post_list():
    tag = request.args.get("tag", "").strip()
    popular_tags = db.list_tag_names(get_db())[:12]
    return render_template("list.html", tag=tag, popular_tags=popular_tags)


@pages_bp.get("/posts/<int:post_id>")
def post_detail(post_id):
    conn = get_db()
    if not db.post_exists(conn, post_id):
        abort(404)
    # 같은 브라우저에서 새로고침할 때마다 조회수가 오르지 않게 본 글 번호를 세션에 남긴다.
    seen = session.get("seen", [])
    if post_id not in seen:
        db.add_view(conn, post_id)
        session["seen"] = (seen + [post_id])[-200:]
    return render_template("detail.html", post_id=post_id)


@pages_bp.get("/write")
def post_write():
    return render_template("write.html")


@pages_bp.get("/assistant")
def assistant():
    return render_template("assistant.html")


# --- 게시글 API (/api/posts) ---

posts_bp = Blueprint("posts", __name__, url_prefix="/api/posts")

TITLE_MAX = 200
AUTHOR_MAX = 50
TAG_MAX = 30
TAGS_MAX_COUNT = 5
PAGE_SIZE_MAX = 100


def _text(data, field, max_len=None):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise invalid(f"{field} 값은 비어 있을 수 없습니다.")
    value = value.strip()
    if max_len and len(value) > max_len:
        raise invalid(f"{field} 값은 {max_len}자 이하여야 합니다.")
    return value


def _tags(data):
    value = data.get("tags", [])
    if not isinstance(value, list) or not all(isinstance(tag, str) for tag in value):
        raise invalid("tags 값은 문자열 배열이어야 합니다.")
    tags, seen = [], set()
    for tag in value:
        tag = tag.strip()
        if not tag or tag.lower() in seen:
            continue
        if len(tag) > TAG_MAX:
            raise invalid(f"태그는 {TAG_MAX}자 이하여야 합니다.")
        seen.add(tag.lower())
        tags.append(tag)
    if len(tags) > TAGS_MAX_COUNT:
        raise invalid(f"태그는 최대 {TAGS_MAX_COUNT}개까지 입력할 수 있습니다.")
    return tags


def _int_arg(name, default, minimum, maximum=None):
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise invalid(f"{name} 값은 정수여야 합니다.") from None
    if value < minimum or (maximum is not None and value > maximum):
        limit = f"{minimum} 이상" + (f" {maximum} 이하" if maximum is not None else "")
        raise invalid(f"{name} 값은 {limit}여야 합니다.")
    return value


def _index(conn, post_id):
    """게시글을 RAG 색인에 반영한다. 실패해도 글 저장은 유지하고 False를 돌려준다."""
    if llm.embedding_ready() is not None:
        return False
    try:
        rag.index_post(conn, post_id)
    except Exception as error:
        current_app.logger.warning("게시글 %s 색인 실패: %s", post_id, error)
        return False
    return True


def _require_post(conn, post_id):
    if not db.post_exists(conn, post_id):
        raise ApiError("NOT_FOUND", f"게시글 {post_id}을(를) 찾을 수 없습니다.", 404)


@posts_bp.get("")
def list_posts():
    q = request.args.get("q", "").strip()
    tag = request.args.get("tag", "").strip()
    page = _int_arg("page", 1, 1)
    size = _int_arg("size", 20, 1, PAGE_SIZE_MAX)
    sort = request.args.get("sort", "latest")
    if sort not in db.LIST_SORTS:
        raise invalid(f"sort 값은 {', '.join(db.LIST_SORTS)} 중 하나여야 합니다.")
    return jsonify(db.list_posts(get_db(), q=q or None, tag=tag or None, page=page, size=size, sort=sort))


@posts_bp.get("/<int:post_id>")
def get_post(post_id):
    post = db.get_post(get_db(), post_id)
    if post is None:
        raise ApiError("NOT_FOUND", f"게시글 {post_id}을(를) 찾을 수 없습니다.", 404)
    return jsonify(post)


@posts_bp.post("")
def create_post():
    data = json_body()
    title = _text(data, "title", TITLE_MAX)
    body = _text(data, "body")
    author = _text(data, "author", AUTHOR_MAX)
    tags = _tags(data)

    conn = get_db()
    post_id = db.create_post(conn, title, body, author, tags)
    indexed = _index(conn, post_id)
    return jsonify({**db.get_post(conn, post_id), "indexed": indexed}), 201


@posts_bp.post("/<int:post_id>/comments")
def create_comment(post_id):
    data = json_body()
    author = _text(data, "author", AUTHOR_MAX)
    body = _text(data, "body")

    conn = get_db()
    _require_post(conn, post_id)
    comment = db.add_comment(conn, post_id, author, body)
    indexed = _index(conn, post_id)
    return jsonify({**comment, "indexed": indexed}), 201


@posts_bp.post("/<int:post_id>/summary")
def summarize_post(post_id):
    result = call_tool(get_db(), "summarize_thread", {"post_id": post_id}, caller="api")
    return jsonify(tool_data(result))


# --- RAG API (/api/rag) ---

rag_bp = Blueprint("rag", __name__, url_prefix="/api/rag")

QUESTION_MAX = 1000
TOP_K_MAX = 10


@rag_bp.post("/ask")
def ask():
    data = json_body()
    question = data.get("question")
    if not isinstance(question, str) or not question.strip():
        raise invalid("question 값은 비어 있을 수 없습니다.")
    if len(question.strip()) > QUESTION_MAX:
        raise invalid(f"question 값은 {QUESTION_MAX}자 이하여야 합니다.")

    top_k = data.get("top_k")
    if top_k is not None and (isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= TOP_K_MAX):
        raise invalid(f"top_k 값은 1 이상 {TOP_K_MAX} 이하의 정수여야 합니다.")

    return jsonify(rag.answer_question(question.strip(), top_k))


@rag_bp.post("/reindex")
def reindex():
    return jsonify(rag.rebuild(get_db()))


# --- Agent API (/api/agent) ---

agent_bp = Blueprint("agent", __name__, url_prefix="/api/agent")


@agent_bp.post("/run")
def run():
    data = json_body()
    try:
        response = agent.run_agent(get_db(), data.get("message"), data.get("context"))
    except agent.AgentInputError as error:
        raise invalid(str(error)) from error
    return jsonify(response)


@agent_bp.get("/runs/<int:run_id>")
def get_run(run_id):
    record = agent.get_run(get_db(), run_id)
    if record is None:
        raise ApiError("NOT_FOUND", f"Agent 실행 기록 {run_id}을(를) 찾을 수 없습니다.", 404)
    return jsonify(record)
