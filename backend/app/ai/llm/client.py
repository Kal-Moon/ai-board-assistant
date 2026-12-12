from google import genai
from google.genai import types
from app.config import Config

client = genai.Client()



def chat(messages: list[dict], system: str | None = None, tools: list[dict] | None = None) -> dict:
    """TODO(D3): LLM API 호출 → 응답(텍스트 또는 tool 호출 요청) 반환"""
    raise NotImplementedError


def embed(texts: list[str], for_query: bool = False) -> list[list[float]]:
    """텍스트 목록 → 임베딩 벡터 목록 (입력과 같은 개수, 같은 순서)
    for_query=False: 저장할 청크 (indexer) / True: 검색 질문 (retriever)
    """
    if not texts:  # None 과 [] 둘 다 막음 (빈 리스트로 API 부르면 400 에러)
        return []
    task_type = "RETRIEVAL_QUERY" if for_query else "RETRIEVAL_DOCUMENT"
    result = client.models.embed_content(
        model=Config.EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type)
    )
    
    return [e.values for e in result.embeddings]
