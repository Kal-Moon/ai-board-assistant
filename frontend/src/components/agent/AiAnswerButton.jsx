// "AI에게 답변 요청" 버튼
// 클릭 → requestAiAnswer(postId) → 로딩 표시 → 완료 시 onDone() 으로 댓글 새로고침
// 흐름은 CommentForm 의 handleSubmit 과 같다 (loading/error 상태 + try/catch/finally)
import { useState } from 'react'
import { requestAiAnswer } from '../../api/agent'

export default function AiAnswerButton({ postId, onDone }) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  async function handleClick() {
    setLoading(true)
    setError(null)
    try {
      await requestAiAnswer(postId)
      onDone() // 댓글 목록 다시 불러오기 → AI 댓글이 바로 보임
    } catch (err) {
      setError(err.message) // 예: "AI가 지금 바빠요. 잠시 후 다시 시도해주세요."
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="ai-answer">
      {/* 기다리는 동안 비활성화: 여러 번 눌러 AI 댓글이 중복으로 생기는 것 방지 */}
      <button className="primary" onClick={handleClick} disabled={loading}>
        {loading ? 'AI가 관련 글을 찾는 중...' : 'AI에게 답변 요청'}
      </button>
      {error && <div className="error">{error}</div>}
    </div>
  )
}
