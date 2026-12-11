import json

import anyio
from mcp import Client

import mcp_server
from tools import TOOLS


def run_with_client(scenario):
    async def main():
        async with Client(mcp_server.server) as client:
            return await scenario(client)

    return anyio.run(main)


def payload(result):
    return json.loads(result.content[0].text)


def test_lists_registry_tools(conn):
    async def scenario(client):
        return await client.list_tools()

    tools = run_with_client(scenario).tools

    assert [tool.name for tool in tools] == list(TOOLS)
    get_post = next(tool for tool in tools if tool.name == "get_post")
    assert get_post.description == TOOLS["get_post"].description
    assert get_post.input_schema["required"] == ["post_id"]


def test_calls_go_through_registry(board, conn):
    async def scenario(client):
        found = await client.call_tool("get_post", {"post_id": board["thread"]})
        missing = await client.call_tool("get_post", {"post_id": 999})
        invalid = await client.call_tool("search_posts", {"date_from": "12/01"})
        unknown = await client.call_tool("nope", {})
        return found, missing, invalid, unknown

    found, missing, invalid, unknown = run_with_client(scenario)

    assert found.is_error is False
    assert payload(found)["data"]["post"]["id"] == board["thread"]

    assert missing.is_error is True
    assert payload(missing)["error"]["code"] == "NOT_FOUND"
    assert payload(invalid)["error"]["code"] == "INVALID_INPUT"
    assert "YYYY-MM-DD" in payload(invalid)["error"]["message"]
    assert payload(unknown)["error"]["code"] == "UNKNOWN_TOOL"

    rows = conn.execute("SELECT caller, tool, ok, error_code FROM tool_logs ORDER BY id").fetchall()
    assert [tuple(row) for row in rows] == [
        ("mcp", "get_post", 1, None),
        ("mcp", "get_post", 0, "NOT_FOUND"),
        ("mcp", "search_posts", 0, "INVALID_INPUT"),
        ("mcp", "nope", 0, "UNKNOWN_TOOL"),
    ]
