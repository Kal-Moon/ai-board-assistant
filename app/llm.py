"""LLM 호출 계층. 다른 코드는 chat(), chat_json(), embed()만 쓴다.

제공자, base URL, API 형식, 모델명은 환경 변수에서 읽고 어댑터(openai, fake)가 처리한다.

메시지 형식 (프로젝트 내부 공통):
    {"role": "system" | "user", "content": str}
    {"role": "assistant", "content": str, "tool_calls": [ToolCall, ...]}
    {"role": "tool", "tool_call_id": str, "content": str}

tool 정의 형식:
    {"name": str, "description": str, "parameters": JSON Schema}
"""

import hashlib
import json
import math
import re
from collections import deque
from dataclasses import dataclass, field
from types import SimpleNamespace

import openai

import config


# --- 공통 타입 ---

class LLMError(Exception):
    """LLM 또는 임베딩 API 호출이 실패했을 때 어댑터가 던지는 공통 오류."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict | None  # 모델이 보낸 인자가 JSON 객체가 아니면 None


@dataclass
class LLMReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class Settings:
    api_key: str
    base_url: str
    model: str
    json_mode: bool = True


# --- Chat Completions 형식 어댑터 (OpenAI 및 같은 형식의 제공자) ---

TIMEOUT_SECONDS = 60
MAX_RETRIES = 2
EMBED_BATCH_SIZE = 64


def _openai_client(settings):
    return openai.OpenAI(
        api_key=settings.api_key,
        base_url=settings.base_url,
        timeout=TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
    )


def _to_api_message(message):
    if message["role"] == "assistant" and message.get("tool_calls"):
        return {
            "role": "assistant",
            "content": message.get("content") or None,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.args or {}, ensure_ascii=False),
                    },
                }
                for call in message["tool_calls"]
            ],
        }
    if message["role"] == "tool":
        return {
            "role": "tool",
            "tool_call_id": message["tool_call_id"],
            "content": message["content"],
        }
    return {"role": message["role"], "content": message["content"]}


def _to_api_tool(tool):
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["parameters"],
        },
    }


def _parse_args(raw):
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _openai_chat(settings, messages, tools, json_mode):
    request = {
        "model": settings.model,
        "messages": [_to_api_message(message) for message in messages],
    }
    if tools:
        request["tools"] = [_to_api_tool(tool) for tool in tools]
    use_json_mode = json_mode and settings.json_mode
    if use_json_mode:
        request["response_format"] = {"type": "json_object"}

    client = _openai_client(settings)
    try:
        try:
            response = client.chat.completions.create(**request)
        except openai.BadRequestError:
            # JSON 모드를 지원하지 않는 모델이면 프롬프트 지시만으로 다시 요청한다.
            if not use_json_mode:
                raise
            request.pop("response_format")
            response = client.chat.completions.create(**request)
    except openai.OpenAIError as error:
        raise LLMError(f"채팅 API 호출에 실패했습니다: {error}") from error

    if not response.choices:
        raise LLMError("채팅 API가 빈 응답을 돌려주었습니다.")
    message = response.choices[0].message
    calls = [
        ToolCall(id=call.id, name=call.function.name, args=_parse_args(call.function.arguments))
        for call in (message.tool_calls or [])
        if call.type == "function"
    ]
    return LLMReply(text=message.content or "", tool_calls=calls)


def _openai_embed(settings, texts):
    client = _openai_client(settings)
    vectors = []
    try:
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            response = client.embeddings.create(model=settings.model, input=batch)
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors.extend(list(item.embedding) for item in ordered)
    except openai.OpenAIError as error:
        raise LLMError(f"임베딩 API 호출에 실패했습니다: {error}") from error
    return vectors


# --- 테스트용 fake 어댑터: 실제 API를 부르지 않는다 ---

EMBED_DIMENSIONS = 256

fake_script = deque()
fake_calls = []


def fake_reset():
    fake_script.clear()
    fake_calls.clear()


def fake_push(*replies):
    """응답을 예약한다. LLMReply, 문자열, 예외, (messages, tools, json_mode)를 받는 함수를 넣을 수 있다."""
    fake_script.extend(replies)


def _fake_chat(settings, messages, tools, json_mode):
    fake_calls.append({"messages": list(messages), "tools": list(tools), "json_mode": json_mode})
    if not fake_script:
        return LLMReply(text="{}" if json_mode else "fake 응답")
    reply = fake_script.popleft()
    if callable(reply):
        reply = reply(messages, tools, json_mode)
    if isinstance(reply, Exception):
        raise reply
    if isinstance(reply, str):
        return LLMReply(text=reply)
    return reply


def _fake_embed_one(text):
    vector = [0.0] * EMBED_DIMENSIONS
    compact = "".join(text.lower().split())
    for index in range(len(compact) - 1):
        digest = hashlib.md5(compact[index : index + 2].encode("utf-8")).digest()
        vector[int.from_bytes(digest[:4], "big") % EMBED_DIMENSIONS] += 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        vector[0] = 1.0
        return vector
    return [value / norm for value in vector]


def _fake_embed(settings, texts):
    return [_fake_embed_one(text) for text in texts]


# 테스트는 fake.push()로 응답을 예약하고 fake.calls로 호출 내용을 확인한다.
fake = SimpleNamespace(chat=_fake_chat, embed=_fake_embed, push=fake_push, reset=fake_reset, calls=fake_calls)


# --- 공개 함수 ---

ADAPTERS = {
    "openai": SimpleNamespace(chat=_openai_chat, embed=_openai_embed),
    "fake": fake,
}


def _adapter(api_format):
    adapter = ADAPTERS.get(api_format)
    if adapter is None:
        supported = ", ".join(sorted(ADAPTERS))
        raise LLMError(f"지원하지 않는 API 형식입니다: {api_format} (지원: {supported})")
    return adapter


def chat_ready():
    """채팅 호출에 필요한 설정이 빠져 있으면 이유를, 준비되었으면 None을 돌려준다."""
    if config.LLM_API_FORMAT == "fake":
        return None
    if not config.LLM_API_KEY:
        return "LLM_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요."
    if not config.CHAT_MODEL:
        return "CHAT_MODEL이 설정되지 않았습니다. .env 파일을 확인하세요."
    return None


def embedding_ready():
    if config.EMBEDDING_API_FORMAT == "fake":
        return None
    if not config.EMBEDDING_API_KEY:
        return "LLM_API_KEY(또는 EMBEDDING_API_KEY)가 설정되지 않았습니다. .env 파일을 확인하세요."
    if not config.EMBEDDING_MODEL:
        return "EMBEDDING_MODEL이 설정되지 않았습니다. .env 파일을 확인하세요."
    return None


def chat(messages, tools=None, json_mode=False):
    problem = chat_ready()
    if problem:
        raise LLMError(problem)
    settings = Settings(
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        model=config.CHAT_MODEL,
        json_mode=config.LLM_JSON_MODE,
    )
    return _adapter(config.LLM_API_FORMAT).chat(settings, messages, tools or [], json_mode)


def embed(texts):
    if not texts:
        return []
    problem = embedding_ready()
    if problem:
        raise LLMError(problem)
    settings = Settings(
        api_key=config.EMBEDDING_API_KEY,
        base_url=config.EMBEDDING_BASE_URL,
        model=config.EMBEDDING_MODEL,
    )
    vectors = _adapter(config.EMBEDDING_API_FORMAT).embed(settings, list(texts))
    if len(vectors) != len(texts):
        raise LLMError(f"임베딩 개수가 맞지 않습니다. (요청 {len(texts)}개, 응답 {len(vectors)}개)")
    return vectors


def parse_json(text):
    """모델 응답에서 JSON 객체를 꺼낸다. 코드 블록이나 앞뒤 설명이 섞여 있어도 찾는다."""
    if not text:
        return None
    candidates = [text.strip()]
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def chat_json(messages):
    """JSON 객체로 답하도록 요청한다. 파싱에 실패하면 한 번 더 시도한다."""
    for _ in range(2):
        reply = chat(messages, json_mode=True)
        data = parse_json(reply.text)
        if data is not None:
            return data
    raise LLMError("모델이 JSON 형식으로 응답하지 않았습니다.")
