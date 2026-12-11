"""HTTP 계층 (Blueprint). 여기서는 딱 3가지만 한다:
1. 요청에서 값 꺼내기 (request.args / request.get_json())
2. service 함수 호출
3. serializer 로 dict 변환해서 반환

로직(검증, DB 조작)은 여기 쓰지 말고 service 로.
에러는 service 가 ApiError 를 던지면 자동으로 JSON 응답이 된다.
"""
