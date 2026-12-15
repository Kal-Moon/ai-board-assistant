// AI 챗봇 사이드 패널
// - App 에 한 번만 렌더 → 페이지를 옮겨도 사라지지 않아서 대화가 유지됨
// - 접힘: 오른쪽 아래 둥근 버튼 / 펼침: 오른쪽 패널 (넓은 화면에선 본문을 밀어냄, 좁은 화면에선 전체 화면)
// - 대화는 sessionStorage 에 저장 → 새로고침해도 남고, 탭을 닫으면 사라짐
// - 답변 속 #번호와 "참고한 글"은 상세 페이지 링크 (글쓰기 화면에선 쓰던 글이 날아가지 않게 새 탭)
// props: open, onOpenChange(bool)  (열림 상태는 App 이 가짐 → 본문 밀어내기에 씀)
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { sendChat } from '../../api/agent'
import useSessionState from '../../hooks/useSessionState'

const MAX_HISTORY = 10 // 서버에 같이 보낼 이전 메시지 수 (길수록 느려지고 토큰이 늘어남)
const EXAMPLES = [
  '프로세스와 스레드는 뭐가 달라?',
  '게시판에서 많이 다룬 주제가 뭐야?',
  'JWT는 어디에 저장해야 안전해?',
]

export default function ChatPanel({ open, onOpenChange }) {
  // 대화: [{ role: 'user' | 'model', content, sources?: [{ post_id, title }] }]
  const [messages, setMessages] = useSessionState('qna_chat_messages', [])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const listRef = useRef(null)

  // 글쓰기/수정 화면에선 링크를 새 탭으로 (같은 탭에서 이동하면 쓰던 글이 사라짐)
  const { pathname } = useLocation()
  const isWriting = pathname === '/posts/new' || pathname.endsWith('/edit')
  const linkProps = isWriting ? { target: '_blank', rel: 'noreferrer' } : {}

  // 답을 기다리는 중에 새로고침하면 질문만 남음 → 대화에서 빼고 입력창에 돌려놓기 (처음 한 번)
  // StrictMode 에선 effect 가 두 번 실행되므로, 두 번 돌아도 한 번만 지워지게 prev 를 보고 판단
  useEffect(() => {
    const last = messages[messages.length - 1]
    if (last?.role !== 'user') return
    setMessages((prev) => (prev[prev.length - 1]?.role === 'user' ? prev.slice(0, -1) : prev))
    setInput(last.content)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // 새 메시지가 생기거나 패널을 열면 맨 아래로 스크롤
  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight
  }, [messages, loading, open])

  async function send(text) {
    const message = text.trim()
    if (!message || loading) return
    // 지금까지의 대화가 history (이번 질문은 message 로 따로 감). 화면용 sources 는 빼고 보냄
    const history = messages.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content }))
    setMessages((prev) => [...prev, { role: 'user', content: message }])
    setInput('')
    setError(null)
    setLoading(true)
    try {
      const res = await sendChat(message, history)
      setMessages((prev) => [...prev, { role: 'model', content: res.answer, sources: res.source_posts || [] }])
    } catch (err) {
      // 실패한 질문은 대화에서 빼고 입력창에 돌려놓음 → 그대로 다시 보내거나 고쳐 보내기 쉽게
      setMessages((prev) => prev.slice(0, -1))
      setInput(message)
      setError(err.message) // 예: "AI 요청 한도를 넘었어요. 1분쯤 뒤에 다시 시도해주세요."
    } finally {
      setLoading(false)
    }
  }

  function handleSubmit(e) {
    e.preventDefault()
    send(input)
  }

  // Enter: 보내기 / Shift+Enter: 줄바꿈
  // isComposing: 한글 조합 중에 누른 Enter 는 글자를 확정하는 용도 → 무시 (안 그러면 마지막 글자가 한 번 더 전송됨)
  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send(input)
    }
  }

  function reset() {
    setMessages([])
    setError(null)
  }

  // 접힘: 버튼만. 컴포넌트는 그대로 살아 있어서 기다리던 답변도 계속 받는다
  if (!open) {
    return (
      <button className="chat-fab" onClick={() => onOpenChange(true)}>
        {loading ? '💬 답변 기다리는 중...' : '💬 AI에게 물어보기'}
      </button>
    )
  }

  return (
    <aside
      className="chat-panel"
      aria-label="AI 챗봇"
      onKeyDown={(e) => { if (e.key === 'Escape' && !e.nativeEvent.isComposing) onOpenChange(false) }}
    >
      <header className="chat-head">
        <div className="chat-title">
          <strong>AI 챗봇</strong>
          <span className="post-meta">게시판 글을 근거로 답해요</span>
        </div>
        <button onClick={reset} disabled={loading || messages.length === 0}>새 대화</button>
        <button onClick={() => onOpenChange(false)} aria-label="챗봇 닫기">✕</button>
      </header>

      {/* aria-live: 화면 낭독기가 새 답변을 읽어 줌 */}
      <div className="chat-messages" ref={listRef} aria-live="polite">
        {messages.length === 0 && !loading && (
          <div className="chat-empty">
            <p className="post-meta">게시판에 쌓인 질문과 답변을 찾아서 답해 드려요. 이렇게 물어보세요.</p>
            <div className="chat-examples">
              {EXAMPLES.map((q) => <button key={q} onClick={() => send(q)}>{q}</button>)}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <div key={i} className={`chat-msg ${m.role}`}>
            {m.role === 'model' ? withPostLinks(m.content, linkProps) : m.content}
            {m.sources?.length > 0 && (
              <div className="chat-sources">
                <span>참고한 글</span>
                {m.sources.map((s) => (
                  <Link key={s.post_id} to={`/posts/${s.post_id}`} {...linkProps}>#{s.post_id} {s.title}</Link>
                ))}
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="chat-msg model loading">관련 글을 찾고 있어요... (AI가 붐비면 1분 넘게 걸릴 수 있어요)</div>
        )}
      </div>

      {error && <div className="error">{error}</div>}

      <form className="chat-form" onSubmit={handleSubmit}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="질문을 입력하세요 (Enter 보내기, Shift+Enter 줄바꿈)"
          rows={2}
          maxLength={2000}
          autoFocus
        />
        <button type="submit" className="primary" disabled={loading || !input.trim()}>보내기</button>
      </form>
    </aside>
  )
}

// 답변 속 "#12" 를 상세 페이지 링크로 (에이전트가 근거 글 번호를 "(#12)" 처럼 붙임)
// split 에 괄호(캡처 그룹)를 쓰면 구분자도 결과에 남는다: "a (#1) b" → ["a (", "#1", ") b"]
function withPostLinks(text, linkProps) {
  return text.split(/(#\d+)/g).map((part, i) => (
    /^#\d+$/.test(part)
      ? <Link key={i} to={`/posts/${part.slice(1)}`} {...linkProps}>{part}</Link>
      : part
  ))
}
