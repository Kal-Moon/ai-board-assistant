import json

import pytest

import config
import llm
from llm import LLMError, LLMReply, ToolCall
from llm import fake


@pytest.mark.parametrize(
    "text, expected",
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('결과는 다음과 같습니다.\n{"a": {"b": 2}}\n이상입니다.', {"a": {"b": 2}}),
        ("JSON 아님", None),
        ("[1, 2]", None),
        ("", None),
    ],
)
def test_parse_json(text, expected):
    assert llm.parse_json(text) == expected


def test_chat_json_retries_once():
    fake.push("JSON 아님", '{"ok": true}')
    assert llm.chat_json([{"role": "user", "content": "질문"}]) == {"ok": True}
    assert len(fake.calls) == 2
    assert all(call["json_mode"] for call in fake.calls)

    fake.push("JSON 아님", "여전히 아님")
    with pytest.raises(LLMError):
        llm.chat_json([{"role": "user", "content": "질문"}])


def test_missing_settings_are_reported(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_FORMAT", "openai")
    monkeypatch.setattr(config, "EMBEDDING_API_FORMAT", "openai")

    with pytest.raises(LLMError, match="LLM_API_KEY"):
        llm.chat([{"role": "user", "content": "질문"}])
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        llm.embed(["본문"])

    monkeypatch.setattr(config, "LLM_API_KEY", "key")
    monkeypatch.setattr(config, "EMBEDDING_API_KEY", "key")
    monkeypatch.setattr(config, "CHAT_MODEL", "")
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "")
    with pytest.raises(LLMError, match="CHAT_MODEL"):
        llm.chat([{"role": "user", "content": "질문"}])
    with pytest.raises(LLMError, match="EMBEDDING_MODEL"):
        llm.embed(["본문"])


def test_unknown_api_format_is_reported(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_FORMAT", "something-else")
    monkeypatch.setattr(config, "LLM_API_KEY", "key")
    with pytest.raises(LLMError, match="something-else"):
        llm.chat([{"role": "user", "content": "질문"}])


def test_fake_embeddings_are_normalized_and_reflect_overlap():
    thread, similar, other = llm.embed(["프로세스와 스레드의 차이", "스레드와 프로세스 차이점", "TCP handshake 순서"])

    def cosine(a, b):
        return sum(x * y for x, y in zip(a, b))

    assert cosine(thread, thread) == pytest.approx(1.0)
    assert cosine(thread, similar) > cosine(thread, other)
    assert llm.embed([]) == []


def test_openai_format_converts_messages_and_tools():
    call = ToolCall(id="call-1", name="get_post", args={"post_id": 3})
    messages = [
        {"role": "system", "content": "규칙"},
        {"role": "assistant", "content": "", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "call-1", "content": '{"ok": true}'},
    ]

    converted = [llm._to_api_message(message) for message in messages]

    assert converted[0] == {"role": "system", "content": "규칙"}
    assert converted[1] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": "call-1", "type": "function", "function": {"name": "get_post", "arguments": '{"post_id": 3}'}}
        ],
    }
    assert converted[2] == {"role": "tool", "tool_call_id": "call-1", "content": '{"ok": true}'}

    tool = {"name": "get_post", "description": "글 조회", "parameters": {"type": "object", "properties": {}}}
    assert llm._to_api_tool(tool) == {"type": "function", "function": tool}


def test_openai_format_parses_tool_arguments():
    assert llm._parse_args('{"post_id": 3}') == {"post_id": 3}
    assert llm._parse_args("") == {}
    assert llm._parse_args("{잘못된 JSON") is None
    assert llm._parse_args("[1]") is None


def test_openai_format_talks_to_a_compatible_server(monkeypatch):
    """Chat Completions 형식을 흉내 내는 로컬 서버로 요청과 응답 변환을 확인한다."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers["Authorization"], body))
            if self.path.endswith("/embeddings"):
                payload = {
                    "object": "list",
                    "model": body["model"],
                    "data": [
                        {"object": "embedding", "index": index, "embedding": [float(index), 1.0]}
                        for index in reversed(range(len(body["input"])))
                    ],
                    "usage": {"prompt_tokens": 1, "total_tokens": 1},
                }
            elif "response_format" in body:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": {"message": "response_format 미지원"}}).encode())
                return
            else:
                payload = {
                    "id": "chatcmpl-1",
                    "object": "chat.completion",
                    "created": 0,
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call-9",
                                        "type": "function",
                                        "function": {"name": "get_post", "arguments": '{"post_id": 3}'},
                                    }
                                ],
                            },
                        }
                    ],
                }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}/custom/v1"
        for name, value in {
            "LLM_API_FORMAT": "openai",
            "EMBEDDING_API_FORMAT": "openai",
            "LLM_API_KEY": "chat-key",
            "EMBEDDING_API_KEY": "embed-key",
            "LLM_BASE_URL": base_url,
            "EMBEDDING_BASE_URL": base_url,
            "CHAT_MODEL": "my-chat-model",
            "EMBEDDING_MODEL": "my-embed-model",
        }.items():
            monkeypatch.setattr(config, name, value)

        tools = [{"name": "get_post", "description": "글 조회", "parameters": {"type": "object", "properties": {}}}]
        reply = llm.chat([{"role": "user", "content": "3번 글"}], tools, json_mode=True)
        vectors = llm.embed(["첫째", "둘째"])
    finally:
        server.shutdown()
        server.server_close()

    assert reply == LLMReply(text="", tool_calls=[ToolCall(id="call-9", name="get_post", args={"post_id": 3})])
    assert vectors == [[0.0, 1.0], [1.0, 1.0]]  # 응답 순서가 뒤집혀 와도 index 순으로 정렬한다

    chat_requests = [item for item in received if item[0] == "/custom/v1/chat/completions"]
    assert len(chat_requests) == 2  # JSON 모드가 거절되면 response_format 없이 다시 요청한다
    assert "response_format" in chat_requests[0][2] and "response_format" not in chat_requests[1][2]
    assert chat_requests[1][1] == "Bearer chat-key"
    assert chat_requests[1][2]["model"] == "my-chat-model"
    assert chat_requests[1][2]["tools"][0]["function"]["name"] == "get_post"

    path, authorization, body = [item for item in received if item[0].endswith("/embeddings")][0]
    assert path == "/custom/v1/embeddings"
    assert authorization == "Bearer embed-key"
    assert body["model"] == "my-embed-model" and body["input"] == ["첫째", "둘째"]
