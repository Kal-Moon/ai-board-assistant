"""Gemini backend의 요청·응답 변환. 네트워크 없이 urlopen을 가짜로 바꿔 보낸 본문과 받은 결과만 본다.

실제 Gemini가 이 형식을 받아들이는지(functionResponse의 role "user", thoughtSignature 되돌려 보내기,
parametersJsonSchema의 additionalProperties)는 키를 넣고 돌려 봐야 안다 (README §8).
"""
import io
import json
import urllib.error

import config
from ai import llm_client, mcp_tools
from tests.fake_llm import no_backend

KEY = "test-key-not-real"


class FakeHTTP:
    """urlopen 자리에 꽂는다. 받은 요청을 기록하고 미리 적은 응답(또는 예외)을 차례로 돌려준다."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, req, timeout=None):
        headers = {k.lower(): v for k, v in req.header_items()}
        self.requests.append({"url": req.full_url, "headers": headers, "body": json.loads(req.data), "timeout": timeout})
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return io.BytesIO(json.dumps(r).encode())


def with_http(fake, fn):
    saved = llm_client.urllib.request.urlopen
    llm_client.urllib.request.urlopen = fake
    llm_client.set_backend(llm_client.GeminiBackend(KEY, "chat-test", "emb-test"))
    try:
        return fn()
    finally:
        llm_client.urllib.request.urlopen = saved
        llm_client.set_backend(None)


def reply(*parts, finish="STOP"):
    return {"candidates": [{"content": {"role": "model", "parts": list(parts)}, "finishReason": finish}]}


def test_request_shape_and_key_in_header_only():
    fake = FakeHTTP(reply({"text": "안녕하세요"}))
    tools = mcp_tools.tool_list(["detect_duplicate", "suggest_tags"])
    out = with_http(fake, lambda: llm_client.chat(
        [{"role": "system", "content": "규칙"}, {"role": "user", "content": "질문"}], tools=tools, tool_choice="required"))
    req = fake.requests[0]
    assert out == {"text": "안녕하세요", "tool_calls": []}
    assert req["url"].endswith("/models/chat-test:generateContent") and KEY not in req["url"]
    assert req["headers"]["x-goog-api-key"] == KEY and req["timeout"] == config.LLM_TIMEOUT_SEC
    body = req["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "규칙"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "질문"}]}]  # system은 contents에 넣지 않는다
    decls = body["tools"][0]["functionDeclarations"]
    assert [d["name"] for d in decls] == ["detect_duplicate", "suggest_tags"]
    assert decls[0]["parametersJsonSchema"]["additionalProperties"] is False
    assert body["toolConfig"] == {"functionCallingConfig": {"mode": "ANY"}}  # required → ANY


def test_tool_turn_is_replayed_as_received_and_results_paired():
    part1 = {"functionCall": {"id": "g1", "name": "detect_duplicate", "args": {"body": "초안"}}, "thoughtSignature": "SIG"}
    part2 = {"functionCall": {"name": "suggest_tags", "args": {"body": "초안"}}}  # id 없는 병렬 요청
    fake = FakeHTTP(reply(part1, part2), reply({"text": "끝"}))
    tools = mcp_tools.tool_list(["detect_duplicate", "suggest_tags"])

    def run():
        msgs = [{"role": "system", "content": "규칙"}, {"role": "user", "content": "점검"}]
        resp = llm_client.chat(msgs, tools=tools, tool_choice="required")
        assert [c["id"] for c in resp["tool_calls"]] == ["g1", "call_2"]  # id가 없으면 llm_client가 붙인다
        assert resp["tool_calls"][0]["arguments"] == {"body": "초안"}
        msgs.append({"role": "assistant", "content": resp["text"], "tool_calls": resp["tool_calls"]})
        for c in resp["tool_calls"]:  # agent.attach와 같은 모양
            msgs.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"], "content": '{"ok": true}'})
        return llm_client.chat(msgs, tools=tools, tool_choice="auto")

    assert with_http(fake, run)["text"] == "끝"
    contents = fake.requests[1]["body"]["contents"]
    assert contents[1] == {"role": "model", "parts": [part1, part2]}  # 서명까지 받은 그대로
    assert contents[2] == {"role": "user", "parts": [
        {"functionResponse": {"name": "detect_duplicate", "response": {"content": '{"ok": true}'}, "id": "g1"}},
        {"functionResponse": {"name": "suggest_tags", "response": {"content": '{"ok": true}'}}}]}  # 만든 id(call_2)는 보내지 않는다
    assert fake.requests[1]["body"]["toolConfig"]["functionCallingConfig"]["mode"] == "AUTO"


def test_code_calls_and_wrap_up_become_text():
    signed = {"functionCall": {"name": "detect_duplicate", "args": {}}, "thoughtSignature": "SIG"}
    msgs = [{"role": "system", "content": "규칙"}, {"role": "user", "content": "점검"},
            # agent.run_code_tool이 넣는 요청: provider_parts가 없다
            {"role": "assistant", "content": "", "tool_calls": [{"id": "forced_detect_duplicate_1", "name": "detect_duplicate", "arguments": {"body": "초안"}}]},
            {"role": "tool", "tool_call_id": "forced_detect_duplicate_1", "name": "detect_duplicate", "content": "결과A"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "name": "detect_duplicate", "arguments": {}, "provider_parts": [signed]}]},
            {"role": "tool", "tool_call_id": "call_1", "name": "detect_duplicate", "content": "결과B"},
            {"role": "user", "content": "지금까지의 tool 결과만으로 답하라."}]
    fake = FakeHTTP(reply({"text": "답"}), reply({"text": "답"}))
    tools = mcp_tools.tool_list(["detect_duplicate"])
    with_http(fake, lambda: (llm_client.chat(msgs, tools=tools), llm_client.chat(msgs, tools=None)))

    with_tools, wrap_up = fake.requests[0]["body"], fake.requests[1]["body"]
    assert with_tools["contents"][1] == {"role": "model", "parts": [{"text": '[tool 요청] detect_duplicate {"body": "초안"}'}]}
    assert with_tools["contents"][3] == {"role": "model", "parts": [signed]}  # 모델이 만든 요청만 구조로 보낸다
    assert "tools" not in wrap_up and "toolConfig" not in wrap_up
    dumped = json.dumps(wrap_up, ensure_ascii=False)
    assert "functionCall" not in dumped and "functionResponse" not in dumped
    assert wrap_up["contents"][-1]["parts"][-2:] == [{"text": "[tool 결과: detect_duplicate]\n결과B"},
                                                     {"text": "지금까지의 tool 결과만으로 답하라."}]
    roles = [c["role"] for c in wrap_up["contents"]]
    assert all(a != b for a, b in zip(roles, roles[1:]))  # 같은 role이 이어지면 한 content로 합친다


def test_errors_become_llm_error():
    http_400 = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"error": {"message": "bad schema"}}'))
    cases = [(http_400, "Gemini 400: bad schema"),
             (TimeoutError("timed out"), "TimeoutError"),
             ({"promptFeedback": {"blockReason": "SAFETY"}}, "blockReason=SAFETY"),
             (reply(finish="MALFORMED_FUNCTION_CALL"), "finishReason=MALFORMED_FUNCTION_CALL")]
    for r, expected in cases:
        def run():
            try:
                llm_client.chat([{"role": "user", "content": "q"}])
            except llm_client.LLMError as e:
                return str(e)
            return "오류 없음"
        msg = with_http(FakeHTTP(r), run)
        assert expected in msg and KEY not in msg, msg


def test_embed_request_and_normalized_result():
    fake = FakeHTTP({"embeddings": [{"values": [3.0, 4.0, 0.0]}, {"values": [0.0, 0.0, 2.0]}]})
    m = with_http(fake, lambda: llm_client.embed(["가나", "다라"]))
    req = fake.requests[0]
    assert req["url"].endswith("/models/emb-test:batchEmbedContents")
    assert req["body"] == {"requests": [{"model": "models/emb-test", "content": {"parts": [{"text": "가나"}]}},
                                        {"model": "models/emb-test", "content": {"parts": [{"text": "다라"}]}}]}
    assert m.shape == (2, 3) and abs(float(m[0][0]) - 0.6) < 1e-6 and abs(float(m[1][2]) - 1.0) < 1e-6


def test_env_selects_gemini_and_no_backend_blocks_it():
    saved = {k: getattr(config, k) for k in (
        "LLM_PROVIDER", "LLM_API_KEY", "CHAT_MODEL", "EMBED_MODEL",
        "CHAT_PROVIDER", "CHAT_FALLBACK_MODELS", "FALLBACK_CHAT_PROVIDER", "EMBED_PROVIDER",
    )}
    try:
        llm_client.set_backend(None)
        config.LLM_PROVIDER, config.LLM_API_KEY, config.CHAT_MODEL, config.EMBED_MODEL = "gemini", "x", "c", "e"
        config.CHAT_PROVIDER = config.CHAT_FALLBACK_MODELS = config.FALLBACK_CHAT_PROVIDER = config.EMBED_PROVIDER = ""
        assert isinstance(llm_client.require_backend(), llm_client.GeminiBackend)  # 만들기만 하고 부르지 않는다
        no_backend()
        assert not llm_client.is_configured()  # 테스트가 실제 키로 네트워크를 부르지 않게 하는 장치
        config.LLM_PROVIDER, config.CHAT_MODEL = "gemini", ""
        try:
            llm_client.require_backend()
            raise AssertionError("모델 이름이 없으면 막아야 한다")
        except llm_client.LLMNotConfigured as e:
            assert "CHAT_MODEL" in str(e)
    finally:
        for k, v in saved.items():
            setattr(config, k, v)
        llm_client.set_backend(None)
