import client from './client'

// → 최상위 댓글 배열, 각 댓글의 replies 에 대댓글
export async function fetchComments(postId) {
  const res = await client.get(`/posts/${postId}/comments`)
  return res.data.items
}

// data: { author_name, password, content, parent_id? }  → 생성된 댓글
export async function createComment(postId, data) {
  const res = await client.post(`/posts/${postId}/comments`, data)
  return res.data
}

// → 수정된 댓글
export async function updateComment(commentId, password, content) {
  const res = await client.patch(`/comments/${commentId}`, { password, content })
  return res.data
}

// DELETE body 는 { data: ... } 로 (204 → 반환값 없음)
export async function deleteComment(commentId, password) {
  await client.delete(`/comments/${commentId}`, { data: { password } })
}

// → 최신 like_count
export async function likeComment(commentId) {
  const res = await client.post(`/comments/${commentId}/like`)
  return res.data.like_count
}
