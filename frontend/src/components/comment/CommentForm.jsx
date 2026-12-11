// 댓글/대댓글 작성 폼
// props: postId, parentId(대댓글이면), onCreated(), onCancel?(대댓글 폼 닫기)
// 작성자명은 localStorage 에 저장해서 다음에 자동 입력
import { useState } from 'react'
import { createComment } from '../../api/comments'
import { getSavedAuthor, saveAuthor } from '../../utils/storage'

export default function CommentForm({ postId, parentId, onCreated, onCancel }) {
  const [authorName, setAuthorName] = useState(getSavedAuthor)
  const [password, setPassword] = useState('')
  const [content, setContent] = useState('')
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(e) {
    e.preventDefault()
    if (!authorName.trim() || !password || !content.trim()) {
      setError('작성자, 비밀번호, 내용을 모두 입력해 주세요.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await createComment(postId, {
        author_name: authorName.trim(),
        password,
        content: content.trim(),
        parent_id: parentId ?? undefined,
      })
      saveAuthor(authorName.trim())
      setContent('') // 작성자/비밀번호는 연달아 쓸 수 있게 유지
      onCreated()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form className={`comment-form ${parentId ? 'is-reply' : ''}`} onSubmit={handleSubmit}>
      <div className="comment-form-row">
        <input value={authorName} onChange={(e) => setAuthorName(e.target.value)} placeholder="작성자" maxLength={50} />
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="비밀번호 (4자 이상)" />
      </div>
      <textarea
        value={content}
        onChange={(e) => setContent(e.target.value)}
        placeholder={parentId ? '답글을 입력하세요' : '답변을 입력하세요'}
        rows={parentId ? 2 : 4}
        maxLength={5000}
      />
      {error && <div className="error">{error}</div>}
      <div className="form-actions">
        {onCancel && <button type="button" onClick={onCancel}>취소</button>}
        <button type="submit" className="primary" disabled={submitting}>
          {submitting ? '등록 중...' : parentId ? '답글 등록' : '댓글 등록'}
        </button>
      </div>
    </form>
  )
}
