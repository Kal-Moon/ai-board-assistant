"""LLM 호출 래퍼. 다른 코드는 SDK 를 직접 import 하지 말고 이 파일 함수만 쓴다.
→ 모델이나 제공사를 바꿀 때 이 파일만 고치면 됨.
"""


def chat(messages: list[dict], system: str | None = None, tools: list[dict] | None = None) -> dict:
    """TODO(D3): LLM API 호출 → 응답(텍스트 또는 tool 호출 요청) 반환"""
    raise NotImplementedError


def embed(texts: list[str]) -> list[list[float]]:
    """TODO(D2): 텍스트 목록 → 임베딩 벡터 목록"""
    raise NotImplementedError
