import client from './client'

// params: { tag, q, sort, page, size }  (undefined/null 인 값은 axios 가 쿼리에서 뺌)
// → { items, total, page, size, total_pages }
export async function fetchPosts(params) {
  const res = await client.get('/posts', { params })
  return res.data
}

// 기본은 조회수 +1 → 상세 페이지 진입 시 한 번만 호출
// countView: false 면 조회수 안 올림 (챗봇 패널이 "지금 보는 글" 제목만 가져올 때)
export async function fetchPost(postId, { countView = true } = {}) {
  const res = await client.get(`/posts/${postId}`, { params: countView ? undefined : { count_view: 0 } })
  return res.data
}

// data: { author_name, password, title, content, tags: [] }
// → 생성된 글 (post_id 로 상세 페이지 이동)
export async function createPost(data) {
  const res = await client.post('/posts', data)
  return res.data
}

// data: { password, title?, content?, tags? }
export async function updatePost(postId, data) {
  const res = await client.patch(`/posts/${postId}`, data)
  return res.data
}

// DELETE 에 body 를 보내려면 { data: ... } 로 감싸야 함 (204 → 반환값 없음)
export async function deletePost(postId, password) {
  await client.delete(`/posts/${postId}`, { data: { password } })
}

// → true / false (틀려도 에러가 아니라 false)
export async function verifyPostPassword(postId, password) {
  const res = await client.post(`/posts/${postId}/verify-password`, { password })
  return res.data.ok
}

// → 최신 like_count
export async function likePost(postId) {
  const res = await client.post(`/posts/${postId}/like`)
  return res.data.like_count
}

// password = 글 비밀번호 → 갱신된 글 (accepted_comment_id 포함)
export async function acceptComment(postId, commentId, password) {
  const res = await client.post(`/posts/${postId}/accept`, { comment_id: commentId, password })
  return res.data
}
