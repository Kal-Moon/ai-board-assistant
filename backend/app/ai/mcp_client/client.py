"""D4: mcp_server 에 접속해서 도구 목록을 받아오고, 도구를 호출한다.

TODO(D4):
- list_tools() → agent/tools.py 형식으로 변환해서 에이전트에 추가
- call_tool(name, args) → MCP 서버에 실행 요청
접속 주소: current_app.config["MCP_SERVER_URL"]
"""


def list_tools() -> list[dict]:
    raise NotImplementedError  # TODO(D4)


def call_tool(name: str, args: dict) -> str:
    raise NotImplementedError  # TODO(D4)
