"""LLM 경계 (설계 §7 + 멀티 프로바이더 · 채팅/임베딩 분리 · 자동 폴백).

지원 공급자 (외부 SDK 없이 표준 라이브러리 HTTP만 사용):
- gemini        : Google Gemini API (generateContent, batchEmbedContents)
- ollama        : 로컬 Ollama (http://localhost:11434/v1, API 키 불필요, 무제한 무료)
- groq          : Groq OpenAI 호환 API (https://api.groq.com/openai/v1, 무료 1,000 RPD)
- openrouter    : OpenRouter OpenAI 호환 API (https://openrouter.ai/api/v1)
- openai_compat : 임의의 OpenAI 호환 엔드포인트 (LM Studio, vLLM 등, BASE_URL 필수)

자동 폴백(RouterBackend):
- 1순위 채팅 모델이 429(한도 초과), 5xx, 타임아웃, 연결 실패를 내면
  같은 공급자의 CHAT_FALLBACK_MODELS → 2순위 FALLBACK_CHAT_PROVIDER 순으로 자동 전환한다.
"""
# --- 풀이: 이 파일은 바깥 LLM API를 부르는 유일한 곳이다. 다른 모듈은 chat()과 embed() 두 함수만 쓰고, 어느 회사 API인지는 모른다.
# --- 공급자마다 요청·응답 모양이 달라서, 공통 모양({"text", "tool_calls"})으로 바꾸는 일을 여기서 한다.
# --- 주의: 11~12행은 '429, 5xx, 타임아웃, 연결 실패'일 때만 넘어간다고 적지만, 아래 RouterBackend.chat은 모든 LLMError에서 다음 모델로 넘어간다(예: 400 잘못된 요청도).
import contextvars
import json
import logging
import urllib.error
import urllib.request

import numpy as np

import config

log = logging.getLogger(__name__)

# OpenAI 호환 공급자의 기본 주소. .env에 BASE_URL을 주면 그 값을 쓴다.
OPENAI_COMPAT_URLS = {
    "ollama": "http://localhost:11434/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
SUPPORTED_PROVIDERS = ("gemini", "ollama", "groq", "openrouter", "openai_compat")


# LLM 쪽 실패는 모두 이 예외 하나로 바꿔 던진다: 부르는 쪽은 공급자와 상관없이 LLMError만 잡으면 된다
class LLMError(Exception):
    """공급자 오류·시간 초과."""


# 설정이 없어서 아예 부를 수 없는 경우. LLMError의 한 종류라 같이 잡힌다.
class LLMNotConfigured(LLMError):
    """키나 공급자가 없거나, 공급자 설정이 비어 있다."""


# 만든 백엔드를 한 번만 만들어 재사용한다(테스트는 set_backend로 가짜 LLM을 끼운다)
_backend = None
_counter = contextvars.ContextVar("llm_calls", default=None)
# --- 풀이: contextvars = 요청(스레드·비동기 작업)마다 따로 갖는 변수. 동시에 들어온 두 요청의 LLM 호출 수가 섞이지 않게 센다.


# 역할: 사용할 백엔드를 직접 지정한다(테스트가 가짜 LLM을 넣을 때)
def set_backend(backend):
    global _backend
    _backend = backend


# 역할: LLM 설정이 되어 있는가? (예외 없이 True/False)
def is_configured():
    try:
        require_backend()
    except LLMNotConfigured:
        return False
    return True


# 역할: 공급자 이름 하나 → 그 공급자를 부르는 객체 하나. 키·주소가 없으면 LLMNotConfigured.
# gemini만 전용 클래스, 나머지(ollama, groq, openrouter, openai_compat)는 OpenAI 호환 클래스 하나를 같이 쓴다.
def _build_single_backend(provider, api_key, chat_model, embed_model, base_url=""):
    provider = (provider or "").strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise LLMNotConfigured(f"지원하지 않는 공급자 '{provider}'입니다 (지원: {', '.join(SUPPORTED_PROVIDERS)})")
    if provider == "gemini":
        if not api_key:
            raise LLMNotConfigured("Gemini API 키가 .env에 없습니다")
        return GeminiBackend(api_key, chat_model, embed_model)
    resolved_url = (base_url or "").strip().rstrip("/") or OPENAI_COMPAT_URLS.get(provider, "")
    if not resolved_url:
        raise LLMNotConfigured(f"공급자 '{provider}'는 BASE_URL이 필요합니다")
    if not (resolved_url.startswith("http://") or resolved_url.startswith("https://")):
        raise LLMNotConfigured(f"BASE_URL은 http:// 또는 https://로 시작해야 합니다 (받은 값: {resolved_url})")
    if provider != "ollama" and not api_key:
    # 로컬 Ollama만 키 없이 허용 (내 컴퓨터에서 도는 서버라 인증이 없다)
        raise LLMNotConfigured(f"공급자 '{provider}'는 API 키가 필요합니다")
    return OpenAICompatBackend(provider, resolved_url, api_key, chat_model, embed_model)


# 역할: .env 설정을 읽어 실제로 쓸 백엔드를 조립한다.
# 채팅: [1순위 모델 → 예비 모델들 → 2순위 공급자] 사슬, 임베딩: 공급자 하나. 둘이 같으면 객체 하나를 같이 쓴다.
def _build_configured_backend():
    chat_provider = (config.CHAT_PROVIDER or config.LLM_PROVIDER or "").strip().lower()
    embed_provider = (config.EMBED_PROVIDER or config.LLM_PROVIDER or "").strip().lower()
    if not chat_provider and not embed_provider:
        raise LLMNotConfigured("LLM_PROVIDER(또는 CHAT_PROVIDER) 값이 .env에 없습니다")

    chat_key = config.CHAT_API_KEY or config.LLM_API_KEY
    embed_key = config.EMBED_API_KEY or config.LLM_API_KEY
    chat_model = (config.CHAT_MODEL or "").strip()
    embed_model = (config.EMBED_MODEL or "").strip()

    if not chat_model or not embed_model:
        raise LLMNotConfigured("CHAT_MODEL과 EMBED_MODEL이 .env에 없습니다 (.env.example 참고)")

    primary_chat = _build_single_backend(chat_provider, chat_key, chat_model, embed_model, config.CHAT_BASE_URL)
    chat_chain = [(f"{chat_provider}:{chat_model}", primary_chat)]

    # 같은 공급자 내 예비 모델 목록 (예: gemini-3.1-flash-lite, gemini-2.5-flash-lite)
    # --- 풀이: 같은 회사의 다른 모델로 먼저 넘어간다. 예: 무료 한도가 모델마다 따로라서, 한 모델이 429(한도 초과)여도 다른 모델은 될 수 있다(한도 수치는 확인하지 않음).
    for raw_m in (config.CHAT_FALLBACK_MODELS or "").split(","):
        fm = raw_m.strip()
        if fm and fm != chat_model:
            fb = _build_single_backend(chat_provider, chat_key, fm, embed_model, config.CHAT_BASE_URL)
            chat_chain.append((f"{chat_provider}:{fm}", fb))

    # 이종 2순위 공급자 폴백 (예: Gemini 429 → Groq 또는 로컬 Ollama)
    # --- 풀이: '이종' = 다른 회사. 같은 회사 모델이 모두 실패하면 Groq나 내 컴퓨터의 Ollama로 넘어간다. 설정이 덜 되어 있으면 경고만 남기고 사슬에서 뺀다.
    fb_provider = (config.FALLBACK_CHAT_PROVIDER or "").strip().lower()
    fb_model = (config.FALLBACK_CHAT_MODEL or "").strip()
    if fb_provider and fb_model:
        fb_key = config.FALLBACK_CHAT_API_KEY or (config.LLM_API_KEY if fb_provider == chat_provider else "")
        try:
            fb_backend = _build_single_backend(fb_provider, fb_key, fb_model, embed_model, config.FALLBACK_CHAT_BASE_URL)
            chat_chain.append((f"{fb_provider}:{fb_model}", fb_backend))
        except LLMNotConfigured as e:
            log.warning("폴백 공급자(%s) 설정 불완전하여 건너뜁니다: %s", fb_provider, e)

    if embed_provider == chat_provider and embed_key == chat_key and (config.EMBED_BASE_URL or "") == (config.CHAT_BASE_URL or ""):
    # 공급자·키·주소가 모두 채팅과 같으면 임베딩도 같은 객체로 부른다
        embed_backend = primary_chat
    else:
        embed_backend = _build_single_backend(embed_provider, embed_key, chat_model, embed_model, config.EMBED_BASE_URL)

    # 단일 Gemini 구성이고 폴백이 없으면 기존과 동일하게 GeminiBackend 반환
    # --- 풀이: 채팅 경로가 하나뿐이고 임베딩도 같은 객체면 RouterBackend로 감쌀 필요가 없으니 그 객체를 그대로 돌려준다.
    if len(chat_chain) == 1 and embed_backend is primary_chat:
        return primary_chat
    return RouterBackend(chat_chain, (f"{embed_provider}:{embed_model}", embed_backend))


# 역할: 백엔드를 처음 필요할 때 한 번 만들고 이후에는 재사용한다(설정이 없으면 여기서 LLMNotConfigured)
def require_backend():
    if _backend is not None:
        return _backend
    set_backend(_build_configured_backend())
    return _backend


def routing_info():
    """모니터 화면(/api/stats)에 보여줄 현재 활성 라우팅 정보."""
    if not is_configured():
        return {"configured": False, "chat_chain": [], "embed_route": None, "last_chat_route": None}
    b = require_backend()
    if isinstance(b, RouterBackend):
        return {
            "configured": True,
            "chat_chain": [label for label, _ in b.chat_chain],
            "embed_route": b.embed_label,
            "last_chat_route": b.last_chat_route,
        }
    chat_p = config.CHAT_PROVIDER or config.LLM_PROVIDER or type(b).__name__
    embed_p = config.EMBED_PROVIDER or config.LLM_PROVIDER or type(b).__name__
    return {
        "configured": True,
        "chat_chain": [f"{chat_p}:{config.CHAT_MODEL}"],
        "embed_route": f"{embed_p}:{config.EMBED_MODEL}",
        "last_chat_route": f"{chat_p}:{config.CHAT_MODEL}",
    }


# 아래 세 함수: Agent 요청 하나가 LLM을 몇 번 불렀는지(chat, embed) 센다. 응답의 llm_calls에 들어간다.
def start_count():
    """요청 하나의 호출 수를 0부터 센다. Agent 요청 시작 때 부른다."""
    _counter.set({"chat": 0, "embed": 0})


def count_calls():
    c = _counter.get()
    return dict(c) if c else {"chat": 0, "embed": 0}


def _tick(kind):
    c = _counter.get()
    if c is not None:
        c[kind] += 1


# 역할: 모델이 준 tool 인자(문자열일 수도 있음)를 딕셔너리로 바꾼다. 예: '{"post_id": 3}' → {"post_id": 3}
# JSON이 아니면 {"_raw": 원문}으로 감싼다 → mcp_tools.validate가 VALIDATION_ERROR로 돌려준다
def _parse_args(raw):
    # JSON으로 읽히지 않는 인자는 {"_raw": 원문}으로 넘긴다: 래퍼의 입력 검증이 VALIDATION_ERROR로 돌려주게 하기 위함 (§7.2)
    # --- 풀이: 여기서 예외를 던지면 Agent 전체가 멈춘다. 대신 이상한 인자를 표시해 넘기면 tool 실패로 기록되고, 모델이 다음 단계에서 고칠 기회를 얻는다.
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {"_raw": raw}
        return parsed if isinstance(parsed, dict) else {"_raw": raw}
    return {"_raw": str(raw)}


# 역할: 채팅 LLM 1번 호출. 돌려주는 것: {"text": 모델 문장, "tool_calls": [{id, name, arguments}]}
# tool_choice: auto = 모델 마음대로, required = 반드시 tool 호출, none = tool 호출 금지
def chat(messages, tools=None, tool_choice="auto"):
    """채팅 호출 1회. tools는 [{"name", "description", "parameters"}] 공통 모양이다."""
    assert tool_choice in ("auto", "required", "none")
    backend = require_backend()
    _tick("chat")
    out = backend.chat(messages, tools=tools, tool_choice=tool_choice)
    calls = []
    for i, c in enumerate(out.get("tool_calls") or []):
        call = {"id": c.get("id") or f"call_{i + 1}", "name": c.get("name", ""), "arguments": _parse_args(c.get("arguments"))}
        if c.get("provider_parts"):  # 공급자 원본 응답. 다음 요청에 그대로 돌려보낼 때만 backend가 쓴다
        # --- 풀이: Gemini는 tool 호출 응답을 다음 요청에 받은 그대로 돌려보내야 하는 경우가 있다(thoughtSignature). 그래서 원본 조각을 보관해 둔다.
            call["provider_parts"] = c["provider_parts"]
        calls.append(call)
    return {"text": out.get("text") or "", "tool_calls": calls}


# 역할: 문장 목록 → 벡터 행렬. EMBED_BATCH(32)개씩 나눠 보내고, 각 벡터를 길이 1로 맞춰 돌려준다.
def embed(texts):
    """문장 목록 → (개수 × 차원) float32 행렬. 행마다 길이 1이라 내적이 곧 코사인 유사도다 (§8.5)."""
    # --- 풀이: 길이 1로 맞춘 벡터끼리는 내적(곱해서 더하기) 값이 코사인 유사도와 같다. 그래서 rag.py가 'M @ q' 한 번으로 점수를 구할 수 있다.
    texts = list(texts)
    if any(not t or not t.strip() for t in texts):
    # 빈 문자열은 API가 오류를 내거나 의미 없는 벡터를 주므로 미리 막는다
        raise ValueError("빈 문자열은 임베딩하지 않는다")
    backend = require_backend()
    out = []
    for i in range(0, len(texts), config.EMBED_BATCH):
        _tick("embed")
        out.extend(backend.embed(texts[i:i + config.EMBED_BATCH]))
    try:
        m = np.asarray(out, dtype=np.float32)
    except ValueError as e:
        raise LLMError("임베딩 벡터의 차원이 서로 다르다") from e
    if m.ndim != 2 or len(m) != len(texts):
        raise LLMError("임베딩 결과 개수나 차원이 맞지 않는다")
    # 각 벡터의 길이로 나눠 길이 1로 만든다(길이 0이면 나눌 수 없어 오류)
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    if (norms == 0).any():
        raise LLMError("길이 0인 벡터가 왔다")
    return m / norms


# ---------- 멀티 프로바이더 라우터 & 자동 폴백 ----------
# --- 풀이: 라우터 = 여러 모델을 순서대로 시도하는 문지기. 앞 모델이 실패하면 다음 모델로 넘어간다(폴백).
class RouterBackend:
    """채팅 체인(1순위 → 예비 모델 → 2순위 공급자)과 독립 임베딩 공급자를 묶는다."""

    def __init__(self, chat_chain, embed_pair):
        self.chat_chain = list(chat_chain)  # [(label, backend), ...]
        # label 예: 'gemini:gemini-3.5-flash-lite'. 로그와 모니터 화면에 어느 경로가 쓰였는지 보여 주는 이름
        self.embed_label, self.embed_backend = embed_pair
        self.last_chat_route = None

    def chat(self, messages, tools=None, tool_choice="auto"):
        errors = []
        for idx, (label, backend) in enumerate(self.chat_chain):
            try:
                out = backend.chat(messages, tools=tools, tool_choice=tool_choice)
                self.last_chat_route = label
                if idx > 0:
                    log.info("채팅 폴백 성공: %s (앞선 오류 %d건)", label, len(errors))
                return out
            except LLMError as e:
            # 실패하면 기록만 남기고 다음 경로로 넘어간다 (오류 종류를 가리지 않음)
                log.warning("채팅 라우트 %s 실패: %s", label, e)
                errors.append(f"{label}: {e}")
        raise LLMError("모든 채팅 공급자 실패 — " + " | ".join(errors))

    # 임베딩은 폴백하지 않는다: 저장된 벡터와 다른 모델의 벡터는 서로 비교할 수 없기 때문으로 도출(코드에 이유 문장은 없음)
    def embed(self, texts):
        return self.embed_backend.embed(texts)


# ---------- OpenAI 호환 공급자 (Ollama / Groq / OpenRouter / LM Studio / vLLM) ----------
# --- 풀이: Ollama, Groq, OpenRouter, LM Studio, vLLM은 모두 OpenAI와 같은 요청 모양(/chat/completions)을 받는다. 그래서 클래스 하나로 모두 부른다.
def openai_messages(messages):
    """공통 메시지 → OpenAI /chat/completions messages 형식."""
    # --- 풀이: 이 프로젝트의 공통 메시지(system/user/assistant/tool)를 OpenAI 형식으로 바꾼다. tool 인자는 OpenAI가 문자열을 요구하므로 JSON 문자열로 바꾼다.
    out = []
    for m in messages:
        role = m["role"]
        if role in ("system", "user"):
            out.append({"role": role, "content": m.get("content") or ""})
        elif role == "assistant":
            calls = m.get("tool_calls") or []
            msg = {"role": "assistant", "content": m.get("content") or None}
            if calls:
                msg["tool_calls"] = [
                    {
                        "id": c.get("id") or f"call_{i + 1}",
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": json.dumps(c.get("arguments") or {}, ensure_ascii=False),
                        },
                    }
                    for i, c in enumerate(calls)
                ]
            elif msg["content"] is None:
            # tool 호출도 문장도 없는 assistant 메시지는 content를 빈 문자열로 (None을 거절하는 공급자가 있어서)
                msg["content"] = ""
            out.append(msg)
        elif role == "tool":
            out.append({
                "role": "tool",
                "tool_call_id": m.get("tool_call_id") or "call_1",
                "name": m.get("name") or "",
                "content": m.get("content") or "",
            })
    return out


def openai_reply(data):
    """OpenAI /chat/completions 응답 → {"text", "tool_calls"}."""
    # --- 풀이: OpenAI 형식 응답에서 첫 번째 답의 문장과 tool 호출만 꺼낸다. 둘 다 비었으면 실패로 본다.
    choices = data.get("choices") or []
    if not choices:
        raise LLMError("OpenAI 호환 공급자가 choices를 돌려주지 않았습니다")
    msg = choices[0].get("message") or {}
    text = msg.get("content") or ""
    calls = []
    for i, tc in enumerate(msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        calls.append({
            "id": tc.get("id") or f"call_{i + 1}",
            "name": fn.get("name", ""),
            "arguments": fn.get("arguments") if fn.get("arguments") is not None else {},
        })
    if not text and not calls:
        raise LLMError(f"응답이 비었습니다 (finish_reason={choices[0].get('finish_reason')})")
    return {"text": text, "tool_calls": calls}


class OpenAICompatBackend:
    def __init__(self, provider, base_url, api_key, chat_model, embed_model):
        cleaned = (base_url or "").strip().rstrip("/")
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise LLMNotConfigured(f"BASE_URL은 http:// 또는 https://로 시작해야 합니다 (받은 값: {cleaned})")
        self.provider = provider
        self.base_url = cleaned
        self.api_key = api_key or ""
        self.chat_model = chat_model
        self.embed_model = embed_model

    # 역할: JSON 요청을 POST로 보내고 JSON 응답을 받는다. HTTP 오류·시간 초과·연결 실패를 모두 LLMError로 바꾼다.
    def _post(self, path, body):
        headers = {"Content-Type": "application/json", "User-Agent": "ai-board-assistant/2.0"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(f"{self.base_url}{path}", data=json.dumps(body).encode("utf-8"), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT_SEC) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
        # HTTP 오류: 응답 본문에서 error.message를 꺼내 '공급자 상태코드: 메시지'로 만든다
            try:
                raw = json.loads(e.read())
                err = raw.get("error")
                msg = err.get("message") if isinstance(err, dict) else (err or e.reason)
            except (ValueError, KeyError, TypeError):
                msg = e.reason
            raise LLMError(f"{self.provider} {e.code}: {msg}") from e
        except (OSError, ValueError) as e:
        # 시간 초과(30초)와 연결 실패는 OSError로 온다
            raise LLMError(f"{self.provider} 호출 실패 ({config.LLM_TIMEOUT_SEC}초 제한): {type(e).__name__}: {e}") from e

    def chat(self, messages, tools=None, tool_choice="auto"):
        body = {"model": self.chat_model, "messages": openai_messages(messages)}
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
                for t in tools
            ]
            body["tool_choice"] = tool_choice
        return openai_reply(self._post("/chat/completions", body))

    def embed(self, texts):
        data = self._post("/embeddings", {"model": self.embed_model, "input": list(texts)})
        items = sorted(data.get("data") or [], key=lambda x: x.get("index", 0))
        # 응답 순서가 요청 순서와 다를 수 있어 index로 다시 줄 세운다
        return [item.get("embedding") for item in items]


# ---------- Gemini (generateContent, batchEmbedContents) ----------
# --- 풀이: Gemini는 요청·응답 모양이 OpenAI와 달라서 전용 클래스를 쓴다. 채팅은 generateContent, 임베딩은 batchEmbedContents 주소로 보낸다.
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
GEMINI_MODES = {"auto": "AUTO", "required": "ANY", "none": "NONE"}
# 공통 tool_choice 값 → Gemini가 쓰는 이름. required → ANY(반드시 함수 호출)


class GeminiBackend:
    def __init__(self, key, chat_model, embed_model):
        self.key, self.chat_model, self.embed_model = key, chat_model, embed_model

    def _post(self, model, method, body):
        req = urllib.request.Request(f"{GEMINI_BASE}{model}:{method}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT_SEC) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read())["error"]["message"]
            except (ValueError, KeyError, TypeError):
                msg = e.reason
            raise LLMError(f"Gemini {e.code}: {msg}") from e
        except (OSError, ValueError) as e:
            raise LLMError(f"Gemini 호출 실패 ({config.LLM_TIMEOUT_SEC}초 제한): {type(e).__name__}: {e}") from e

    def chat(self, messages, tools=None, tool_choice="auto"):
        body = {"contents": gemini_contents(messages, structured=bool(tools))}
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        # Gemini는 system 메시지를 대화에 넣지 않고 systemInstruction 칸에 따로 받는다
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t["description"], "parametersJsonSchema": t["parameters"]} for t in tools]}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": GEMINI_MODES[tool_choice]}}
        return gemini_reply(self._post(self.chat_model, "generateContent", body))

    def embed(self, texts):
        body = {"requests": [{"model": f"models/{self.embed_model}", "content": {"parts": [{"text": t}]}} for t in texts]}
        return [e.get("values") for e in self._post(self.embed_model, "batchEmbedContents", body).get("embeddings") or []]


def gemini_reply(data):
    """generateContent 응답 → {"text", "tool_calls"}. 첫 요청에 이 turn의 parts 원본을 붙인다 (thoughtSignature를 받은 그대로 돌려보내기 위함)."""
    # --- 풀이: thoughtSignature = Gemini가 생각 과정에 붙이는 서명. 다음 요청에 원본 그대로 돌려보내지 않으면 tool 호출 이어가기가 실패할 수 있어서 원본을 보관한다.
    cands = data.get("candidates") or []
    if not cands:
        raise LLMError(f"Gemini가 답을 주지 않았다 (blockReason={(data.get('promptFeedback') or {}).get('blockReason')})")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    # thought(모델의 생각 과정) 조각은 답 문장에서 뺀다
    calls = [{"id": p["functionCall"].get("id"), "name": p["functionCall"].get("name", ""), "arguments": p["functionCall"].get("args") or {}}
             for p in parts if "functionCall" in p]
    if not text and not calls:
        raise LLMError(f"Gemini 응답이 비었다 (finishReason={cands[0].get('finishReason')})")
    if calls:
        calls[0]["provider_parts"] = parts
    return {"text": text, "tool_calls": calls}


def gemini_contents(messages, structured):
    """공통 메시지 → Gemini contents."""
    # --- 풀이: Gemini 대화는 user/model 두 역할만 있고, 같은 역할이 연달아 오면 하나로 합쳐야 한다. tool 결과는 user 역할의 functionResponse로 보낸다.
    out, calls, fc_parts = [], [], None

    # 같은 역할이 연달아 오면 앞 메시지에 이어 붙이는 도우미
    def add(role, parts):
        parts = [p for p in parts if p.get("text") != ""]
        if not parts:
            return
        if out and out[-1]["role"] == role:
            out[-1]["parts"].extend(parts)
        else:
            out.append({"role": role, "parts": parts})

    for m in messages:
        if m["role"] == "user":
            add("user", [{"text": m["content"]}])
        elif m["role"] == "assistant":
            calls = m.get("tool_calls") or []
            raw = calls[0].get("provider_parts") if calls else None
            if structured and raw:
            # 원본 조각이 있으면(Gemini가 만든 tool 호출) 받은 그대로 다시 넣는다
                fc_parts = [p["functionCall"] for p in raw if "functionCall" in p]
                out.append({"role": "model", "parts": raw})
            else:
            # 원본이 없으면(코드가 만든 호출 등) 'tool 요청'을 문장으로 적어 넣는다
                fc_parts = None
                add("model", [{"text": m.get("content") or ""}] +
                    [{"text": f"[tool 요청] {c['name']} {json.dumps(c['arguments'], ensure_ascii=False)}"} for c in calls])
        elif m["role"] == "tool":
            if fc_parts is None:
            # 짝이 되는 원본 함수 호출이 없으면 결과도 문장으로 넣는다
                add("user", [{"text": f"[tool 결과: {m.get('name', '')}]\n{m['content']}"}])
                continue
            fc = fc_parts[[c["id"] for c in calls].index(m["tool_call_id"])]
            # 이 tool 결과가 몇 번째 호출의 답인지 tool_call_id로 찾아 짝을 맞춘다
            resp = {"name": fc["name"], "response": {"content": m["content"]}}
            if fc.get("id"):
                resp["id"] = fc["id"]
            add("user", [{"functionResponse": resp}])
    return out
