// 상세 페이지: /posts/:postId
import { useParams } from 'react-router-dom'
import CommentList from '../components/comment/CommentList.jsx'
import CommentForm from '../components/comment/CommentForm.jsx'

export default function PostDetailPage() {
  const { postId } = useParams()

  // TODO(D1):
  // 1. fetchPost(postId), fetchComments(postId) 호출 (Promise.all)
  //    ⚠ StrictMode 개발 모드에선 useEffect 가 2번 실행 → 조회수 2 증가해 보임 (배포 시엔 정상)
  // 2. 제목/작성자/날짜/조회수/좋아요/태그/본문 표시 (본문 줄바꿈: white-space: pre-wrap)
  // 3. 좋아요 버튼 → likePost
  // 4. [수정] → PasswordModal → verifyPostPassword 성공 시 navigate(`/posts/${postId}/edit`, { state: { password } })
  // 5. [삭제] → PasswordModal → deletePost → navigate('/')
  // 6. 404 면 "삭제되었거나 없는 글입니다"
  // TODO(D3): <AiAnswerButton />

  return (
    <div>
      <div className="todo">TODO: 게시글 #{postId} 본문</div>
      <CommentList comments={[]} onChanged={() => {}} />
      <CommentForm postId={postId} onCreated={() => {}} />
    </div>
  )
}
