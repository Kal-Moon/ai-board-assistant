import client from './client'

// TODO(D1): categories.js 패턴대로 구현 (res.data 반환)

// params: { category_id, tag, q, sort, page, size }
// → { items, total, page, size, total_pages }
export async function fetchPosts(params) {
  // client.get('/posts', { params })
  throw new Error('TODO: fetchPosts')
}

export async function fetchPost(postId) {
  throw new Error('TODO: fetchPost')
}

// data: { category_id, author_name, password, title, content, tags: [] }
export async function createPost(data) {
  throw new Error('TODO: createPost')
}

// data: { password, title?, content?, category_id?, tags? }
export async function updatePost(postId, data) {
  throw new Error('TODO: updatePost')
}

// ⚠ axios 에서 DELETE 에 body 보내려면: client.delete(url, { data: { password } })
export async function deletePost(postId, password) {
  throw new Error('TODO: deletePost')
}

export async function verifyPostPassword(postId, password) {
  throw new Error('TODO: verifyPostPassword')
}

export async function likePost(postId) {
  throw new Error('TODO: likePost')
}

export async function acceptComment(postId, commentId, password) {
  throw new Error('TODO: acceptComment')
}
