import client from './client'

// AI 답변 생성 요청 → 생성된 AI 댓글
// AI 가 검색·생성하느라 10~30초 걸리므로 timeout 넉넉하게 (body 없음 → 두 번째 인자 null)
export async function requestAiAnswer(postId) {
  const res = await client.post(`/agent/posts/${postId}/answer`, null, { timeout: 120000 })
  return res.data
}

// 챗봇에게 질문 → { answer, sources, source_posts: [{ post_id, title }], tool_source }
// history: 이전 대화 [{ role: 'user' | 'model', content }] (서버는 기억하지 않으므로 매번 같이 보냄)
// postId : 지금 보고 있는 글 번호 (상세 페이지에서만). 서버가 글 내용을 질문 앞에 붙여서 "이 글" 을 알아들음
// 에이전트가 검색 → 글 읽기 → 답변을 여러 번 오가고, AI 가 붐비면 더 느려져서 timeout 을 넉넉하게 (3분)
export async function sendChat(message, history, postId) {
  const body = { message, history }
  if (postId) body.post_id = postId
  const res = await client.post('/agent/chat', body, { timeout: 180000 })
  return res.data
}

// 글 작성 중 "비슷한 질문" 추천 (RAG 의미 검색)
// options: { exclude: 수정 중인 글 id, size } → [{ post_id, title, snippet, score }]
export async function fetchSimilarPosts(query, { exclude, size } = {}) {
  const res = await client.get('/posts/similar', { params: { q: query, exclude, size } })
  return res.data.items
}
