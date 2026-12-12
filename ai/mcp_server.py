"""MCP 서버: TOOL_SPECS 중 mcp=True인 tool 7개를 stdio로 노출한다 (설계 §9.7 + 과제 6종 + 운영자 보조).

실행: python ai/mcp_server.py   (게시판과 같은 board.db를 읽는다. 먼저 python -m db.seed)
stdout은 JSON-RPC 메시지 통로라서 로그는 모두 stderr로 보낸다 (§9.6). 그래서 로깅 설정을 다른 import보다 먼저 한다.
"""
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # 스크립트 경로로 띄워도 config, db, ai를 찾게 하기 위함
    sys.path.insert(0, str(ROOT))

from ai import mcp_tools  # noqa: E402


def _call(name, **args):
    # None은 "보내지 않음"으로 바꿔 run_tool의 기본값과 필수 검사가 그대로 동작하게 한다
    result = mcp_tools.run_tool(name, {k: v for k, v in args.items() if v is not None}, "standalone")
    return json.dumps(result, ensure_ascii=False)  # ok:false도 정상 응답으로 돌려준다: 통신은 성공했고 tool이 실패한 것이다


def search_posts(keyword: str | None = None, tag: str | None = None, days: int | None = None, limit: int | None = None) -> str:
    return _call("search_posts", keyword=keyword, tag=tag, days=days, limit=limit)


def get_post(post_id: int) -> str:
    return _call("get_post", post_id=post_id)


def summarize_thread(post_id: int) -> str:
    return _call("summarize_thread", post_id=post_id)


def suggest_tags(body: str, title: str | None = None) -> str:
    return _call("suggest_tags", body=body, title=title)


def detect_duplicate(body: str, title: str | None = None, top_k: int | None = None) -> str:
    return _call("detect_duplicate", body=body, title=title, top_k=top_k)


def create_post_draft(topic: str, details: str | None = None, style: str | None = None) -> str:
    return _call("create_post_draft", topic=topic, details=details, style=style)


def analyze_moderation(days: int | None = None, post_id: int | None = None, min_comments: int | None = None) -> str:
    return _call("analyze_moderation", days=days, post_id=post_id, min_comments=min_comments)


WRAPPERS = [
    search_posts,
    get_post,
    summarize_thread,
    suggest_tags,
    detect_duplicate,
    create_post_draft,
    analyze_moderation,
]
for _fn in WRAPPERS:
    _fn.__doc__ = mcp_tools.TOOL_SPECS[_fn.__name__]["description"]  # 설명문도 TOOL_SPECS 한 곳에서 온다


def main():
    from mcp.server import MCPServer  # 함수 안에서 연다: mcp가 없어도 이 파일을 import해 래퍼를 테스트할 수 있게 하기 위함

    server = MCPServer("ai-board-assistant")
    for fn in WRAPPERS:
        server.tool()(fn)
    logging.getLogger(__name__).info("MCP 서버 시작: %s", ", ".join(f.__name__ for f in WRAPPERS))
    server.run()


if __name__ == "__main__":
    main()
