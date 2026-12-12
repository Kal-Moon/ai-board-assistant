"""멀티 프로바이더(OpenAI 호환: Ollama/Groq/OpenRouter) 및 자동 폴백 라우터 테스트. 네트워크 호출 없음."""
import io
import json
import urllib.error
import urllib.request

import config
from ai import llm_client


class _Resp:
    def __init__(self, body):
        self.body = json.dumps(body).encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _stub_urlopen(replies):
    seen = []
    it = iter(replies)

    def fake(req, timeout=None):
        seen.append({
            "url": req.full_url,
            "headers": {k.lower(): v for k, v in req.header_items()},
            "body": json.loads(req.data.decode("utf-8")),
            "timeout": timeout,
        })
        nxt = next(it)
        if isinstance(nxt, Exception):
            raise nxt
        return _Resp(nxt)

    orig = urllib.request.urlopen
    urllib.request.urlopen = fake
    return seen, orig


def test_openai_compat_chat_tools_and_ollama_no_auth():
    seen, orig = _stub_urlopen([{
        "choices": [{
            "message": {
                "content": None,
                "tool_calls": [{
                    "id": "call_abc",
                    "type": "function",
                    "function": {"name": "get_post", "arguments": '{"post_id": 3}'},
                }],
            }
        }]
    }])
    try:
        b = llm_client.OpenAICompatBackend("ollama", "http://localhost:11434/v1", "", "qwen2.5:7b", "bge-m3")
        llm_client.set_backend(b)
        out = llm_client.chat(
            [{"role": "system", "content": "규칙"}, {"role": "user", "content": "3번 글"}],
            tools=[{"name": "get_post", "description": "글 조회", "parameters": {"type": "object"}}],
            tool_choice="required",
        )
    finally:
        urllib.request.urlopen = orig
        llm_client.set_backend(None)

    assert seen[0]["url"] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in seen[0]["headers"]
    assert seen[0]["body"]["tool_choice"] == "required"
    assert out["tool_calls"] == [{"id": "call_abc", "name": "get_post", "arguments": {"post_id": 3}}]


def test_openai_compat_embed_and_bearer_auth():
    seen, orig = _stub_urlopen([{
        "data": [
            {"index": 1, "embedding": [0.0, 3.0]},
            {"index": 0, "embedding": [4.0, 0.0]},
        ]
    }])
    try:
        b = llm_client.OpenAICompatBackend("groq", "https://api.groq.com/openai/v1", "gsk_test", "llama-3.3-70b-versatile", "emb")
        llm_client.set_backend(b)
        vecs = llm_client.embed(["첫째", "둘째"])
    finally:
        urllib.request.urlopen = orig
        llm_client.set_backend(None)

    assert seen[0]["url"] == "https://api.groq.com/openai/v1/embeddings"
    assert seen[0]["headers"]["authorization"] == "Bearer gsk_test"
    assert list(vecs[0]) == [1.0, 0.0] and list(vecs[1]) == [0.0, 1.0]


def test_openai_compat_http_error_raises_llm_error():
    err = urllib.error.HTTPError("https://api.groq.com/openai/v1/chat/completions", 429, "Too Many Requests", {},
                                 io.BytesIO(b'{"error": {"message": "rate limit"}}'))
    _seen, orig = _stub_urlopen([err])
    try:
        b = llm_client.OpenAICompatBackend("groq", "https://api.groq.com/openai/v1", "k", "m", "e")
        try:
            b.chat([{"role": "user", "content": "hi"}])
        except llm_client.LLMError as e:
            assert "groq 429" in str(e) and "rate limit" in str(e)
            return
        raise AssertionError("429가 LLMError로 바뀌지 않았다")
    finally:
        urllib.request.urlopen = orig


class _FailingBackend:
    def __init__(self, msg):
        self.msg = msg
        self.calls = 0

    def chat(self, messages, tools=None, tool_choice="auto"):
        self.calls += 1
        raise llm_client.LLMError(self.msg)

    def embed(self, texts):
        raise llm_client.LLMError(self.msg)


class _OkBackend:
    def __init__(self, text="폴백 성공"):
        self.text = text
        self.calls = 0
        self.embed_calls = 0

    def chat(self, messages, tools=None, tool_choice="auto"):
        self.calls += 1
        return {"text": self.text, "tool_calls": []}

    def embed(self, texts):
        self.embed_calls += 1
        return [[1.0, 0.0] for _ in texts]


def test_router_backend_falls_back_on_error_and_splits_embed():
    primary = _FailingBackend("Gemini 429: quota exceeded")
    secondary = _OkBackend("Groq 응답")
    embedder = _OkBackend()
    router = llm_client.RouterBackend(
        [("gemini:flash-lite", primary), ("groq:llama-3.3", secondary)],
        ("gemini:embedding-2", embedder),
    )
    llm_client.set_backend(router)
    try:
        res = llm_client.chat([{"role": "user", "content": "질문"}])
        vecs = llm_client.embed(["문장"])
        info = llm_client.routing_info()
    finally:
        llm_client.set_backend(None)

    assert res["text"] == "Groq 응답"
    assert primary.calls == 1 and secondary.calls == 1
    assert embedder.embed_calls == 1 and vecs.shape == (1, 2)
    assert router.last_chat_route == "groq:llama-3.3"
    assert info["chat_chain"] == ["gemini:flash-lite", "groq:llama-3.3"]
    assert info["embed_route"] == "gemini:embedding-2"


def test_build_configured_backend_with_fallbacks_and_split_providers():
    saved = {k: getattr(config, k) for k in (
        "LLM_PROVIDER", "LLM_API_KEY", "CHAT_MODEL", "EMBED_MODEL",
        "CHAT_PROVIDER", "CHAT_API_KEY", "CHAT_BASE_URL", "CHAT_FALLBACK_MODELS",
        "FALLBACK_CHAT_PROVIDER", "FALLBACK_CHAT_MODEL", "FALLBACK_CHAT_API_KEY", "FALLBACK_CHAT_BASE_URL",
        "EMBED_PROVIDER", "EMBED_API_KEY", "EMBED_BASE_URL",
    )}
    llm_client.set_backend(None)
    try:
        config.LLM_PROVIDER = "gemini"
        config.LLM_API_KEY = "dummy_gemini_key"
        config.CHAT_PROVIDER = ""
        config.CHAT_MODEL = "gemini-3.5-flash-lite"
        config.CHAT_FALLBACK_MODELS = "gemini-3.1-flash-lite, gemini-2.5-flash-lite"
        config.FALLBACK_CHAT_PROVIDER = "ollama"
        config.FALLBACK_CHAT_MODEL = "qwen2.5:7b"
        config.FALLBACK_CHAT_API_KEY = ""
        config.FALLBACK_CHAT_BASE_URL = ""
        config.EMBED_PROVIDER = "gemini"
        config.EMBED_MODEL = "gemini-embedding-2"

        b = llm_client.require_backend()
        assert isinstance(b, llm_client.RouterBackend)
        assert [lbl for lbl, _ in b.chat_chain] == [
            "gemini:gemini-3.5-flash-lite",
            "gemini:gemini-3.1-flash-lite",
            "gemini:gemini-2.5-flash-lite",
            "ollama:qwen2.5:7b",
        ]
        assert b.embed_label == "gemini:gemini-embedding-2"
    finally:
        llm_client.set_backend(None)
        for k, v in saved.items():
            setattr(config, k, v)
