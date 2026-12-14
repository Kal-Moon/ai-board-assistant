import client from './client'

// AI 답변 생성 요청 → 생성된 AI 댓글
// AI 가 검색·생성하느라 10~30초 걸리므로 timeout 넉넉하게 (body 없음 → 두 번째 인자 null)
export async function requestAiAnswer(postId) {
  const res = await client.post(`/agent/posts/${postId}/answer`, null, { timeout: 120000 })
  return res.data
}

// 글 작성 중 "비슷한 질문" 추천 (RAG 의미 검색)
// options: { exclude: 수정 중인 글 id, size } → [{ post_id, title, snippet, score }]
export async function fetchSimilarPosts(query, { exclude, size } = {}) {
  const res = await client.get('/posts/similar', { params: { q: query, exclude, size } })
  return res.data.items
}
