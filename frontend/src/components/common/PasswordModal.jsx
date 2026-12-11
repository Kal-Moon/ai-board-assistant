// 비로그인 게시판의 핵심 컴포넌트
// 글/댓글 수정·삭제·채택 전에 비밀번호를 입력받는 모달
// props: open, title, description?, confirmLabel?, onConfirm(password), onClose
// - onConfirm 이 Promise 를 반환하면: 성공 → 모달 닫힘 / 실패 → 모달 안에 e.message 표시
import { useEffect, useState } from 'react'

export default function PasswordModal({ open, title = '비밀번호 확인', description, confirmLabel = '확인', onConfirm, onClose }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  // 열릴 때마다 초기화
  useEffect(() => {
    if (open) {
      setPassword('')
      setError(null)
      setSubmitting(false)
    }
  }, [open])

  // ESC 로 닫기
  useEffect(() => {
    if (!open) return
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  async function handleSubmit(e) {
    e.preventDefault()
    if (!password) {
      setError('비밀번호를 입력해 주세요.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await onConfirm(password)
      onClose()
    } catch (err) {
      setError(err.message)
      setSubmitting(false)
    }
  }

  return (
    // 바깥(어두운 배경) 클릭 → 닫기, 안쪽 클릭은 전파 막기
    <div className="modal-backdrop" onClick={onClose}>
      <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={handleSubmit}>
        <h3>{title}</h3>
        {description && <p className="post-meta">{description}</p>}
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="비밀번호"
          autoFocus
        />
        {error && <div className="error">{error}</div>}
        <div className="modal-actions">
          <button type="button" onClick={onClose}>취소</button>
          <button type="submit" className="primary" disabled={submitting}>
            {submitting ? '처리 중...' : confirmLabel}
          </button>
        </div>
      </form>
    </div>
  )
}
