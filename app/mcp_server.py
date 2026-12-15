"""MCP 서버 (stdio). Claude 등 MCP 클라이언트에 연결하거나 `python app/tests/mcp_client.py`로 확인.

tool의 설명, 입력 형식, 본체는 mcp_tools.py에 있고 여기서는 MCP 규격으로 노출만 한다.
그래서 Agent와 외부 AI 앱이 같은 설명을 보고, 검증과 로그도 call_tool()에서 공통 처리된다.

prompt는 사용자가 직접 골라 쓰는 요청서다(Claude Code에서는 /mcp__board-helper__weekly_report).
tool은 LLM이 언제 부를지 정하고, prompt는 사람이 언제 쓸지 정한다. 지시문은 Agent와 같은 agent.EXTRA를 쓴다.

resource는 앱이나 사용자가 대화에 붙이는 읽기 전용 자료다. 글 하나가 board://posts/{id} 주소 하나다.
글이 1만 개라 목록은 50개씩 나눠 주고(cursor = 마지막으로 준 글, 키셋 방식), 숨긴 글은 tool처럼 없는 글로 본다.
"""
import json
from datetime import datetime

import anyio
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError
from mcp.types import (INTERNAL_ERROR, INVALID_PARAMS, CallToolResult, GetPromptResult, ListPromptsResult, ListResourcesResult,
                       ListResourceTemplatesResult, ListToolsResult, Prompt, PromptArgument, PromptMessage,
                       ReadResourceResult, Resource, ResourceTemplate, TextContent, TextResourceContents, Tool,
                       ToolAnnotations)

import agent
import db
import mcp_tools


async def list_tools(_ctx, _params):
    return ListToolsResult(tools=[
        Tool(name=t["name"], description=t["description"], inputSchema=t["input_schema"],
             annotations=ToolAnnotations(readOnlyHint=True))  # 글과 댓글을 바꾸는 tool은 없다
        for t in mcp_tools.tool_defs()])


async def call_tool(_ctx, params):
    args = {k: v for k, v in (params.arguments or {}).items() if v is not None}
    out = await anyio.to_thread.run_sync(mcp_tools.call_tool, params.name, args)  # DB와 API를 기다리는 동안 서버가 멈추지 않게
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(out, ensure_ascii=False))],
                          isError=not out["ok"])


# 이름: (설명, Agent 요청 유형, 인자 [(이름, 설명, 필수)], 요청 문장)
PROMPTS = {
    "check_draft": ("새 글 초안이 기존 글과 겹치는지 보고 제목과 태그를 추천받는다.", "duplicate_check",
                    [("title", "초안 제목", True), ("body", "초안 본문", False)],
                    "이 글을 게시판에 올려도 될까요?\n제목: {title}\n본문: {body}"),
    "weekly_report": ("최근 7일 동안 많이 나온 주제를 정리한다.", "weekly_report", [],
                      "이번 주 많이 나온 주제를 알려줘"),
    "thread_summary": ("게시글 하나의 댓글 흐름과 분위기를 정리한다.", "thread_summary",
                       [("post_id", "게시글 번호 (예: 16)", True)], "#{post_id} 게시글 댓글 흐름을 정리해줘"),
    "moderation": ("논쟁이 심한 댓글이 있는 글을 찾는다.", "moderation", [], "논쟁이 심한 댓글이 있는지 봐줘"),
}


async def list_prompts(_ctx, _params):
    return ListPromptsResult(prompts=[
        Prompt(name=name, description=desc,
               arguments=[PromptArgument(name=a, description=d, required=req) for a, d, req in args])
        for name, (desc, _, args, _) in PROMPTS.items()])


async def get_prompt(_ctx, params):
    if params.name not in PROMPTS:
        raise MCPError(INVALID_PARAMS, f"없는 prompt: {params.name}")
    desc, intent, args, request = PROMPTS[params.name]
    given = {k: v.strip() for k, v in (params.arguments or {}).items() if v and v.strip()}
    if missing := [a for a, _, req in args if req and a not in given]:
        raise MCPError(INVALID_PARAMS, f"필수 인자가 없습니다: {', '.join(missing)}")
    post_id = given.get("post_id")
    if post_id is not None and not _positive_int(post_id):  # MCP는 prompt 인자를 문자열로 보낸다
        raise MCPError(INVALID_PARAMS, "post_id는 양의 정수여야 합니다")
    text = agent._system(intent, int(post_id) if post_id else None) + "\n\n요청: " + request.format(
        **{a: given.get(a, "(없음)") for a, _, _ in args})
    return GetPromptResult(description=desc, messages=[PromptMessage(role="user", content=TextContent(type="text", text=text))])


POST_URI, PAGE = "board://posts/", 50


def _positive_int(s):
    return s.isascii() and s.isdigit() and int(s) > 0


def _parse_cursor(cursor):
    """cursor = "마지막으로 준 글의 created_at|id". 없으면 가장 최신부터."""
    if not cursor:
        return None, None
    created_at, _, post_id = cursor.rpartition("|")
    try:
        datetime.fromisoformat(created_at)
    except ValueError:
        created_at = None
    if created_at is None or not _positive_int(post_id):
        raise MCPError(INVALID_PARAMS, f"잘못된 cursor: {cursor}")
    return created_at, int(post_id)


async def list_resources(_ctx, params):
    created_at, post_id = _parse_cursor(params.cursor if params else None)
    posts = await anyio.to_thread.run_sync(db.posts_before, created_at, post_id, PAGE + 1)  # 하나 더 읽어 다음 쪽이 있는지 안다
    more, posts = len(posts) > PAGE, posts[:PAGE]
    return ListResourcesResult(
        resources=[Resource(uri=f"{POST_URI}{p['id']}", name=f"post-{p['id']}", title=f"[#{p['id']}] {p['title']}",
                            mime_type="application/json") for p in posts],
        next_cursor=f"{posts[-1]['created_at']}|{posts[-1]['id']}" if more else None)


async def list_resource_templates(_ctx, _params):
    return ListResourceTemplatesResult(resource_templates=[
        ResourceTemplate(name="post", uri_template=POST_URI + "{post_id}", mime_type="application/json",
                         description="게시글 하나의 본문과 댓글 (예: board://posts/16)")])


async def read_resource(_ctx, params):
    post_id = params.uri.removeprefix(POST_URI)
    if not (params.uri.startswith(POST_URI) and _positive_int(post_id)):
        raise MCPError(INVALID_PARAMS, f"없는 resource: {params.uri}")
    # call_tool을 거쳐야 tool과 같은 검증을 받고 tool_logs에도 남는다
    out = await anyio.to_thread.run_sync(mcp_tools.call_tool, "get_post", {"post_id": int(post_id)})
    if not out["ok"]:  # 2026-07-28 스펙: resource 없음은 -32602
        code = INVALID_PARAMS if out["error"]["code"] == "NOT_FOUND" else INTERNAL_ERROR
        raise MCPError(code, out["error"]["message"])
    return ReadResourceResult(contents=[TextResourceContents(uri=params.uri, mime_type="application/json",
                                                             text=json.dumps(out["result"], ensure_ascii=False))])


server = Server("board-helper", on_list_tools=list_tools, on_call_tool=call_tool,
                on_list_prompts=list_prompts, on_get_prompt=get_prompt,
                on_list_resources=list_resources, on_list_resource_templates=list_resource_templates,
                on_read_resource=read_resource,
                instructions="정글 학습 게시판의 글을 찾고 읽는 도구. 글을 언급할 때는 [#id] 제목 형식을 쓴다.")


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    db.init()
    anyio.run(main)
