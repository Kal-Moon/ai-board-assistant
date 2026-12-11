def build_document(post) -> str:
    """글 1개 → 인덱싱할 텍스트 1개
    TODO(D2): "[카테고리] 제목\n본문\n\n[채택 답변] ...\n[댓글] ..." 형태로 합치기
              (삭제된 댓글 제외, 채택 답변은 앞쪽에 배치해 가중치 효과)
    """
    raise NotImplementedError


def split(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """TODO(D2): 긴 텍스트를 겹치게 잘라서 청크 목록으로"""
    raise NotImplementedError
