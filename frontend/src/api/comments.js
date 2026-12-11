import client from './client'

// TODO(D1)

export async function fetchComments(postId) {
  throw new Error('TODO: fetchComments')
}

// data: { author_name, password, content, parent_id? }
export async function createComment(postId, data) {
  throw new Error('TODO: createComment')
}

export async function updateComment(commentId, password, content) {
  throw new Error('TODO: updateComment')
}

export async function deleteComment(commentId, password) {
  throw new Error('TODO: deleteComment')
}

export async function likeComment(commentId) {
  throw new Error('TODO: likeComment')
}
