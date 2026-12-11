# mcp_server (D4)

게시판 기능을 **MCP 도구**로 노출하는 별도 프로세스.
- 우리 백엔드의 Agent (`backend/app/ai/mcp_client`) 가 여기에 접속해서 도구를 씀
- Claude Desktop / Claude Code 같은 외부 MCP 클라이언트도 게시판을 도구로 쓸 수 있게 됨

## 데이터 접근 방식
이 서버는 DB 에 직접 붙지 않고 **Flask REST API(`http://localhost:5000/api`)를 호출**한다.
→ 검증/비밀번호/소프트삭제 로직을 service 한 곳에서만 관리할 수 있음.

## 실행
```
pip install -r requirements.txt
python server.py
```
