import json
import logging
import time

from app.ai.rag import retriever
from app.serializers import comment_to_dict, post_to_detail
from app.services import comment_service, post_service, tag_service
from app.utils.errors import ApiError, bad_request

logger = logging.getLogger(__name__)  # 로그에 "app.ai.agent.tools" 라는 이름이 붙음 → 어디서 남긴 로그인지 보임


# ---------- 1. 등록 장치 ----------

TOOLS: list[dict] = []  # LLM 에게 보여줄 설명 목록 → chat(tools=TOOLS)
FUNCS: dict = {}        # 이름 → 실제 함수 (run_tool 이 여기서 찾음)


def register(func, description: str, parameters: dict) -> None:
    """tool 하나를 FUNCS 와 TOOLS 에 한 번에 등록 (이름은 함수 이름에서 자동으로 → 두 곳이 어긋날 일 없음)"""
    name = func.__name__  # 함수가 가진 자기 이름 문자열. list_tags.__name__ == "list_tags"
    FUNCS[name] = func
    TOOLS.append({"name": name, "description": description, "parameters": parameters})


def tool(description: str, parameters: dict):
    """데코레이터 버전: 함수 위에 @tool(설명, 스키마) 를 붙이면 register 까지 해준다

    @tool("설명", {...})          ← ① tool("설명", {...}) 이 먼저 실행돼서 deco 를 돌려줌
    def list_tags(): ...          ← ② 그 deco 에 list_tags 가 들어감 = list_tags = deco(list_tags)
    """
    def deco(func):
        register(func, description, parameters)  # 바깥의 description, parameters 를 기억해서 씀 (클로저)
        return func  # 함수를 그대로 돌려줘야 함. 안 돌려주면 list_tags 가 None 이 돼버림
    return deco


# ---------- 2. 도구들 (함수 위에 @tool 로 등록) ----------

@tool(
    "게시판에서 질문과 의미가 비슷한 기존 글을 찾는다. 답하기 전에 먼저 호출해서 근거가 될 글을 찾을 것. "
    "결과의 snippet 이 짧으니 자세한 내용은 get_post 로 읽을 것.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "검색할 질문 문장"},
            "tag": {"type": "string", "description": "이 태그가 붙은 글로만 좁힐 때 (선택)"},
        },
        "required": ["query"],
    },
)
def search_posts(query: str, tag: str | None = None):
    # 이 함수만의 입력 검사: 틀리면 bad_request 를 던진다 → run_tool 의 except ApiError 가 잡음
    if not isinstance(query, str) or not query.strip():
        raise bad_request("query 는 비어 있지 않은 문자열이어야 합니다.")
    return retriever.search_similar(query, tag=tag)  # [{post_id, title, snippet, score}]


@tool(
    "글 하나의 본문과 댓글(답변)을 가져온다. search_posts 로 찾은 글의 내용을 근거로 확인할 때 쓴다.",
    {
        "type": "object",
        "properties": {
            "post_id": {"type": "integer", "description": "게시글 번호 (search_posts 결과의 post_id)"},
        },
        "required": ["post_id"],
    },
)
def get_post(post_id: int):
    # LLM 이 정수를 12.0 처럼 실수로 보낼 때가 있어서 정수로 맞춘다 (12.5 같은 건 거부)
    if isinstance(post_id, float) and post_id.is_integer():
        post_id = int(post_id)
    if not isinstance(post_id, int) or isinstance(post_id, bool) or post_id < 1:
        raise bad_request("post_id 는 1 이상의 정수여야 합니다.")
    # 글이 없으면 post_service 가 알아서 ApiError(404) 를 던진다 → 여기서 따로 검사 안 해도 됨
    post = post_service.get_post(post_id, increase_view=False)  # Agent 가 읽을 땐 조회수 +1 안 함
    result = post_to_detail(post)  # 모델 객체 → dict
    result["comments"] = [comment_to_dict(c) for c in comment_service.list_comments(post_id)]
    return result


@tool(
    "많이 쓰인 태그와 글 수를 가져온다. search_posts 의 tag 값을 고를 때 쓴다.",
    {"type": "object", "properties": {}},  # 인자 없음
)
def list_tags():
    return tag_service.list_popular_tags()  # 이미 [{"name": ..., "count": ...}] 형태라 그대로 반환


# ---------- 3. 실행 ----------

def run_tool(name: str, args: dict) -> str:
    """오류가 나도 예외를 밖으로 던지지 않고 {"error", "message"} 를 결과로 돌려준다
    → runner 는 죽지 않고, LLM 이 오류를 읽고 고쳐서 다시 부르거나 "없다"고 답할 수 있다
    """
    started = time.perf_counter()  # 걸린 시간 재기 시작
    output = _execute(name, args)
    elapsed_ms = (time.perf_counter() - started) * 1000

    # 호출 로그: 성공이든 실패든 호출마다 한 줄 (개발자용. LLM 에게는 안 감)
    ok = not output.startswith('{"error"')
    logger.info("tool=%s args=%s ok=%s %.0fms", name, args, ok, elapsed_ms)
    return output


def _execute(name: str, args: dict) -> str:
    """실제 실행 + 오류 처리. run_tool 이 로그를 한 곳에서 남길 수 있게 분리"""
    func = FUNCS.get(name)  # [] 대신 .get: 없는 이름이면 KeyError 대신 None
    if func is None:  # ① 없는 tool 이름 (모든 tool 공통)
        return _error("UNKNOWN_TOOL", f"없는 도구입니다: {name}. 사용 가능: {', '.join(FUNCS)}")

    try:
        result = func(**(args or {}))  # args 가 None 으로 와도 빈 dict 로
    except TypeError as e:  # ② 인자 누락 / 모르는 인자 (파이썬이 호출 단계에서 자동으로 터뜨림)
        return _error("INVALID_ARGS", f"인자가 맞지 않습니다: {e}")
    except ApiError as e:  # ③ 각 함수의 입력 검사(bad_request) + service 의 404 등
        return _error(e.code, e.message)
    except Exception:  # ④ 그 밖의 장애 (DB, 임베딩 API ...) → 꼭 맨 마지막에
        # LLM 에게는 짧게만 알려주고, 진짜 원인(스택 트레이스)은 개발자가 볼 수 있게 로그에 남긴다
        logger.exception("tool 실행 실패: tool=%s args=%s", name, args)
        return _error("TOOL_FAILED", f"{name} 실행 중 오류가 발생했습니다.")

    return json.dumps(result, ensure_ascii=False)  # 무엇이 오든 JSON 문자열 하나로 통일


def _error(code: str, message: str) -> str:
    """오류 결과도 성공 결과처럼 JSON 문자열로"""
    return json.dumps({"error": code, "message": message}, ensure_ascii=False)
