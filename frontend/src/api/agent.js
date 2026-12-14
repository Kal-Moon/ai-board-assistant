import client from './client'

// TODO(D3): AI 답변 생성 요청 (오래 걸리므로 timeout 넉넉하게)
export async function requestAiAnswer(postId) {
  throw new Error('TODO: requestAiAnswer')
}

// 글 작성 중 "비슷한 질문" 추천 (RAG 의미 검색)
// options: { exclude: 수정 중인 글 id, size } → [{ post_id, title, snippet, score }]
export async function fetchSimilarPosts(query, { exclude, size } = {}) {
  const res = await client.get('/posts/similar', { params: { q: query, exclude, size } })
  return res.data.items
}
