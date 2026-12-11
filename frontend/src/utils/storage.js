// 비로그인 게시판이라 브라우저(localStorage)에 기억해 두는 것들
const AUTHOR_KEY = 'qna_author_name'
const LIKED_KEY = 'qna_liked' // { post: [id...], comment: [id...] }

// 작성자명: 한 번 쓰면 다음 글/댓글 작성 때 자동 입력
export function getSavedAuthor() {
  return localStorage.getItem(AUTHOR_KEY) || ''
}

export function saveAuthor(name) {
  if (name) localStorage.setItem(AUTHOR_KEY, name)
}

// 좋아요 중복 방지 (서버는 막지 않으므로 브라우저 단위로만)
function readLiked() {
  try {
    return JSON.parse(localStorage.getItem(LIKED_KEY)) || {}
  } catch {
    return {}
  }
}

export function hasLiked(type, id) {
  return (readLiked()[type] || []).includes(Number(id))
}

export function markLiked(type, id) {
  const liked = readLiked()
  liked[type] = [...new Set([...(liked[type] || []), Number(id)])]
  localStorage.setItem(LIKED_KEY, JSON.stringify(liked))
}
