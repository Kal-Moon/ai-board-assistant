"""비즈니스 로직 계층.

왜 api 가 아니라 여기에 로직을 두나?
→ D3 Agent 도구, D4 MCP 서버가 "게시글 검색", "댓글 달기" 같은 기능을
  HTTP 요청 없이 이 함수들을 그대로 호출해서 재사용하기 위해서.

규칙
- request / jsonify 를 쓰지 않는다 (순수 파이썬 인자 → 모델 반환)
- 실패는 app.utils.errors 의 ApiError 를 raise
- db.session.commit() 은 service 에서 한다
"""
