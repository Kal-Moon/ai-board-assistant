// 상세 페이지: /posts/:postId
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { acceptComment, deletePost, fetchPost, likePost, verifyPostPassword } from '../api/posts'
import { fetchComments } from '../api/comments'
import { formatDate } from '../utils/format'
import { hasLiked, markLiked } from '../utils/storage'
import CommentList from '../components/comment/CommentList.jsx'
import CommentForm from '../components/comment/CommentForm.jsx'
import PasswordModal from '../components/common/PasswordModal.jsx'

export default function PostDetailPage() {
  const { postId } = useParams()
  const navigate = useNavigate()

  const [post, setPost] = useState(null)
  const [error, setError] = useState(null)
  const [comments, setComments] = useState([])
  const [liked, setLiked] = useState(false)
  const [modal, setModal] = useState(null) // null | 'edit' | 'delete'

  // 1. 글 불러오기 (조회수 +1)
  //    StrictMode 개발 모드에선 effect 가 2번 실행돼 조회수가 2 오르므로, 같은 글은 한 번만 요청
  const requestedRef = useRef(null)
  useEffect(() => {
    if (requestedRef.current === postId) return
    requestedRef.current = postId
    setPost(null)
    setError(null)
    setLiked(hasLiked('post', postId))
    fetchPost(postId)
      .then((p) => { if (requestedRef.current === postId) setPost(p) })
      .catch((e) => { if (requestedRef.current === postId) setError(e) })
  }, [postId])

  // 2. 댓글 불러오기 (작성/수정/삭제 후 다시 호출)
  const loadComments = useCallback(() => {
    fetchComments(postId).then(setComments).catch(() => setComments([]))
  }, [postId])
  useEffect(loadComments, [loadComments])

  // 3. 좋아요 (브라우저당 한 번)
  async function handleLike() {
    if (liked) return
    try {
      const likeCount = await likePost(postId)
      setPost((p) => ({ ...p, like_count: likeCount }))
      markLiked('post', postId)
      setLiked(true)
    } catch (e) {
      alert(e.message)
    }
  }

  // 4. 수정: 비밀번호 확인 → 수정 페이지로 (비밀번호와 기존 글을 state 로 넘김)
  async function handleEditConfirm(password) {
    const ok = await verifyPostPassword(postId, password)
    if (!ok) throw new Error('비밀번호가 일치하지 않습니다.') // → 모달에 표시
    navigate(`/posts/${postId}/edit`, { state: { password, post } })
  }

  // 5. 삭제 → 목록으로
  async function handleDeleteConfirm(password) {
    await deletePost(postId, password)
    navigate('/', { replace: true })
  }

  // 채택: 글 비밀번호로 → 갱신된 글(accepted_comment_id)로 교체
  async function handleAccept(commentId, password) {
    setPost(await acceptComment(postId, commentId, password))
  }

  // 목록에서 들어왔으면 뒤로가기(필터/페이지 유지), 바로 들어왔으면 목록으로
  function goBack() {
    if (window.history.state?.idx > 0) navigate(-1)
    else navigate('/')
  }

  // 6. 없는 글 / 에러 / 로딩
  if (error) {
    return (
      <div className="empty">
        <p>{error.status === 404 ? '삭제되었거나 없는 글입니다.' : error.message}</p>
        <Link to="/">목록으로</Link>
      </div>
    )
  }
  if (!post) return <div className="empty">불러오는 중...</div>

  const visibleCommentCount = comments.reduce(
    (n, c) => n + (c.is_deleted ? 0 : 1) + c.replies.filter((r) => !r.is_deleted).length, 0,
  )

  return (
    <div className="post-detail">
      <button className="link-button" onClick={goBack}>← 목록</button>

      <header className="post-detail-head">
        <div className="post-item-head">
          <span className="badge">{post.category.name}</span>
          {post.is_resolved && <span className="badge badge-resolved">해결됨</span>}
        </div>
        <h2>{post.title}</h2>
        <div className="post-meta">
          {post.author_name} · {formatDate(post.created_at)} · 조회 {post.view_count}
        </div>
      </header>

      <div className="post-content">{post.content}</div>

      {post.tags.length > 0 && (
        <div className="tags">
          {post.tags.map((t) => (
            <Link key={t} to={`/?tag=${encodeURIComponent(t)}`} className="tag">#{t}</Link>
          ))}
        </div>
      )}

      <div className="post-actions">
        <button onClick={handleLike} disabled={liked} className={liked ? 'liked' : ''}>
          👍 좋아요 {post.like_count}
        </button>
        <div className="spacer" />
        <button onClick={() => setModal('edit')}>수정</button>
        <button onClick={() => setModal('delete')}>삭제</button>
      </div>

      {/* TODO(D3): <AiAnswerButton postId={postId} onDone={loadComments} /> */}

      <section className="comments-section">
        <h3>답변 {visibleCommentCount}</h3>
        <CommentList
          comments={comments}
          postId={postId}
          acceptedCommentId={post.accepted_comment_id}
          onChanged={loadComments}
          onAccept={handleAccept}
        />
        <CommentForm postId={postId} onCreated={loadComments} />
      </section>

      <PasswordModal
        open={modal === 'edit'}
        title="글 수정"
        description="글을 작성할 때 입력한 비밀번호를 입력하세요."
        onConfirm={handleEditConfirm}
        onClose={() => setModal(null)}
      />
      <PasswordModal
        open={modal === 'delete'}
        title="글 삭제"
        description="삭제한 글은 되돌릴 수 없습니다."
        confirmLabel="삭제"
        onConfirm={handleDeleteConfirm}
        onClose={() => setModal(null)}
      />
    </div>
  )
}
