from app.ai.llm.client import embed
from app.ai.rag import vector_store


def search_similar(query: str, top_k: int = 5, tag: str | None = None, min_score = 0.7) -> list[dict]:
    """질문 텍스트 → 유사한 글 [{post_id, title, snippet, score}]
    1. embed([query]) → vector_store.query
    2. 같은 post_id 청크가 여러 개면 최고 점수 하나만 (중복 제거)
    3. 사용처: 글 작성 화면 "비슷한 질문" 추천, D3 Agent 의 검색 도구
    """
    if not query or not query.strip(): return []
    
    total = vector_store.collection.count()
    if total == 0:
        return []

    e = embed([query], for_query=True)[0]
    where = {"tags": {"$contains": tag.lower()}} if tag else None
    n = top_k * 3
        
    while True:
        chunks = vector_store.query(e, top_k=min(n, total), where=where)
        best = {}
        low = False
        for chunk in chunks:
            score = 1- chunk["distance"]
            if score < min_score:
                low = True
                break
            post_id = chunk["metadata"]["post_id"]
            if post_id not in best:
                best[post_id] = chunk

        if low or len(best) >= top_k or n >= total:
            break
        n *= 2

    results = []
    for chunk in list(best.values())[:top_k]:
        post_id = chunk["metadata"]["post_id"]
        title = chunk["metadata"]["title"]
        text = chunk["document"]
        # 청크 맨 앞의 "제목: ..." / "태그: ..." 줄은 빼고 본문만 (제목은 화면에 따로 보이므로)
        for label in ("제목: ", "태그: "):
            if text.startswith(label):
                text = text.partition("\n")[2]  # 첫 줄바꿈 뒤 전부 (줄바꿈이 없으면 "")
        if len(text) > 120:
            text = text[:120] + "..."

        score = round(1-chunk["distance"], 3)
                
        results.append({
            "post_id": post_id,
            "title": title,
            "snippet": text,
            "score": score,
        })

    return results


    
    

    
    

    
