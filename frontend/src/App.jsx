// 라우트 정의 + 모든 페이지에 떠 있는 AI 챗봇 패널
import { Routes, Route, Link } from 'react-router-dom'
import PostListPage from './pages/PostListPage.jsx'
import PostDetailPage from './pages/PostDetailPage.jsx'
import PostWritePage from './pages/PostWritePage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'
import ChatPanel from './components/agent/ChatPanel.jsx'
import useSessionState from './hooks/useSessionState.js'

export default function App() {
  // 챗봇 패널 열림 여부. 여기(App)에 두는 이유:
  // 1) ChatPanel 이 <Routes> 밖에 있어서 페이지를 옮겨도 대화가 유지됨
  // 2) 열려 있을 때 본문에 chat-open 클래스를 붙여 넓은 화면에선 패널이 본문을 가리지 않게 (index.css)
  const [chatOpen, setChatOpen] = useSessionState('qna_chat_open', false)

  return (
    <>
      <div className={`app ${chatOpen ? 'chat-open' : ''}`}>
        <header className="app-header">
          <Link to="/">Q&A 게시판</Link>
          <Link to="/posts/new">질문하기</Link>
        </header>
        <main>
          <Routes>
            <Route path="/" element={<PostListPage />} />
            <Route path="/posts/new" element={<PostWritePage />} />
            <Route path="/posts/:postId" element={<PostDetailPage />} />
            <Route path="/posts/:postId/edit" element={<PostWritePage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </main>
      </div>
      <ChatPanel open={chatOpen} onOpenChange={setChatOpen} />
    </>
  )
}
