import base64
import logging
import math

from google import genai
from google.genai import errors, types
from app.config import Config
from app.utils.errors import ApiError

logger = logging.getLogger(__name__)

client = genai.Client()


# ---------- messages 형식 (runner 가 쌓고, chat() 이 Gemini 형식으로 변환) ----------
# {"role": "user",  "content": "질문"}
# {"role": "model", "content": "답변"}
# {"role": "model", "tool_calls": [{"name", "args", "id", "signature"}]}   ← chat() 이 돌려준 tool_calls 그대로
# {"role": "tool",  "name": "search_posts", "result": <아무 값>, "id": ...}  ← tool 실행 결과
# signature: 생각하는 모델이 function_call 에 붙이는 서명(bytes)을 base64 문자열로 바꾼 것.
#            다음 요청에 빠지면 400 에러 → JSON 으로 오가도 되게 문자열로 들고 다닌다.


def _to_contents(messages: list[dict]) -> list[types.Content]:
    """우리 dict 대화 기록 → Gemini Content 리스트 (순서 그대로)
    연속된 tool 결과는 한 Content(role=user) 에 parts 여러 개로 묶는다 (한 턴에 tool 여러 개 호출한 경우)
    """
    contents: list[types.Content] = []
    for m in messages:
        role = m["role"]

        if role == "tool":
            result = m.get("result")
            part = types.Part.from_function_response(
                name=m["name"],
                response=result if isinstance(result, dict) else {"result": result},  # dict 만 받음
                id=m.get("id"),
            )
            last = contents[-1] if contents else None
            if last and last.role == "user" and last.parts and last.parts[0].function_response:
                last.parts.append(part)
            else:
                contents.append(types.Content(role="user", parts=[part]))
            continue

        gemini_role = "model" if role in ("model", "assistant") else "user"
        parts: list[types.Part] = []
        if m.get("content"):
            parts.append(types.Part.from_text(text=m["content"]))
        for call in m.get("tool_calls") or []:
            sig = call.get("signature")
            parts.append(types.Part(
                function_call=types.FunctionCall(name=call["name"], args=call.get("args") or {}, id=call.get("id")),
                thought_signature=base64.b64decode(sig) if sig else None,
            ))
        if parts:
            contents.append(types.Content(role=gemini_role, parts=parts))
    return contents


def _to_tools(tools: list[dict] | None) -> list[types.Tool] | None:
    """[{"name", "description", "parameters"(JSON Schema)}] → [types.Tool]  (없으면 None)
    MCP list_tools 의 inputSchema 도 JSON Schema 라서 D4 에서 그대로 재사용 가능
    """
    if not tools:
        return None
    decls = [
        types.FunctionDeclaration(
            name=t["name"],
            description=t.get("description", ""),
            parameters_json_schema=t.get("parameters") or {"type": "object", "properties": {}},
        )
        for t in tools
    ]
    return [types.Tool(function_declarations=decls)]


def chat(messages: list[dict], system: str | None = None, tools: list[dict] | None = None) -> dict:
    """대화 기록 → LLM 한 번 호출 → {"text": 최종 답변 | None, "tool_calls": [{"name", "args", "id", "signature"}]}
    - tool_calls 가 비어 있으면 최종 답변, 있으면 runner 가 실행해서 결과를 messages 에 붙이고 다시 호출
    - 상태를 갖지 않는다: 대화 기록은 runner 가 들고 매번 전체를 넘긴다
    - 선언만 넘기므로 SDK 가 tool 을 자동 실행하지 않는다
    """
    if not messages:  # 빈 contents 로 부르면 400 에러
        raise ValueError("messages 가 비어 있습니다")

    try:
        response = client.models.generate_content(
            model=Config.LLM_MODEL,
            contents=_to_contents(messages),
            config=types.GenerateContentConfig(
                system_instruction=system,
                tools=_to_tools(tools),
                temperature=0.3,
            ),
        )
    except errors.APIError as e:
        # Gemini 쪽 에러(503 과부하, 404 모델 없음 등)를 우리 ApiError 로 바꿔 던진다
        # → utils/errors.py 핸들러가 {"error": "AI_UNAVAILABLE", ...} 503 JSON 으로 응답 (라우트는 try 불필요)
        # from e: 원래 Gemini 에러를 원인으로 연결해 둔다
        # 에러 핸들러는 원인을 출력하지 않으므로 여기서 로그를 남긴다 (429 한도 초과인지 503 과부하인지 구분용)
        logger.warning("Gemini API 오류 %s %s: %s", e.code, e.status, e.message)
        if e.code == 429:
            # 무료 등급 한도: 모델별로 분당 5회 + 하루 20회. 에이전트 답변 1번에 LLM 을 3~4번 부르므로 금방 걸림
            wait = _retry_after_seconds(e)
            if wait and wait > 120:  # 몇 분 넘게 기다리라고 하면 분당 한도가 아니라 하루 한도
                when = f"약 {round(wait / 3600)}시간" if wait >= 3600 else f"약 {math.ceil(wait / 60)}분"
                raise ApiError(429, "AI_RATE_LIMITED", f"오늘 AI 사용 한도를 다 썼어요. {when} 뒤에 다시 쓸 수 있어요.") from e
            raise ApiError(429, "AI_RATE_LIMITED", "AI 요청 한도를 넘었어요. 1분쯤 뒤에 다시 시도해주세요.") from e
        raise ApiError(503, "AI_UNAVAILABLE", "AI가 지금 바빠요. 잠시 후 다시 시도해주세요.") from e

    # 첫 번째 후보의 parts 에서 텍스트와 tool 호출을 골라낸다
    candidate = response.candidates[0] if response.candidates else None
    parts = (candidate.content.parts if candidate and candidate.content else None) or []

    texts, tool_calls = [], []
    for p in parts:
        if p.function_call:
            tool_calls.append({
                "name": p.function_call.name,
                "args": dict(p.function_call.args or {}),
                "id": p.function_call.id,
                "signature": base64.b64encode(p.thought_signature).decode() if p.thought_signature else None,
            })
        elif p.text and not p.thought:  # 생각 요약(thought) 은 답변에서 제외
            texts.append(p.text)

    return {"text": "".join(texts) or None, "tool_calls": tool_calls}

def _retry_after_seconds(e: errors.APIError) -> float | None:
    """429 응답에 들어 있는 "몇 초 뒤에 다시 시도하라"(RetryInfo.retryDelay, 예: "60709s") → 초. 없으면 None
    e.details = {"error": {"details": [{"@type": "...RetryInfo", "retryDelay": "60709s"}, ...]}}
    """
    details = e.details.get("error", {}).get("details", []) if isinstance(e.details, dict) else []
    for item in details:
        if item.get("@type", "").endswith("RetryInfo"):
            try:
                return float(str(item.get("retryDelay", "")).rstrip("s"))
            except ValueError:
                return None
    return None


def embed(texts: list[str], for_query: bool = False) -> list[list[float]]:
    """텍스트 목록 → 임베딩 벡터 목록 (입력과 같은 개수, 같은s 순서)
    for_query=False: 저장할 청크 (indexer) / True: 검색 질문 (retriever)
    """
    if not texts:  # None 과 [] 둘 다 막음 (빈 리스트로 API 부르면 400 에러)
        return []
    task_type = "RETRIEVAL_QUERY" if for_query else "RETRIEVAL_DOCUMENT"
    result = client.models.embed_content(
        model=Config.EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type)
    )
    
    return [e.values for e in result.embeddings]
