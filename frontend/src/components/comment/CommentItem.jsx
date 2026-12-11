// 댓글 하나 (+ 대댓글들)
// - 작성자 · 날짜 · 좋아요 · [답글] [수정] [삭제] [채택]
// - 수정: 그 자리에서 textarea + 비밀번호 / 삭제·채택: PasswordModal
// - 삭제된 댓글(is_deleted): "삭제된 댓글입니다." 회색, 버튼 숨김
// props: comment, postId, acceptedCommentId, isReply, onChanged(), onAccept(commentId, password)
import { useState } from 'react'
import { deleteComment, likeComment, updateComment } from '../../api/comments'
import { formatDate } from '../../utils/format'
import { hasLiked, markLiked } from '../../utils/storage'
import PasswordModal from '../common/PasswordModal.jsx'
import CommentForm from './CommentForm.jsx'

export default function CommentItem({ comment, postId, acceptedCommentId, isReply = false, onChanged, onAccept }) {
  const [likeCount, setLikeCount] = useState(comment.like_count)
  const [liked, setLiked] = useState(() => hasLiked('comment', comment.comment_id))
  const [modal, setModal] = useState(null) // null | 'delete' | 'accept'
  const [replying, setReplying] = useState(false)

  // 수정 모드
  const [editing, setEditing] = useState(false)
  const [editContent, setEditContent] = useState(comment.content)
  const [editPassword, setEditPassword] = useState('')
  const [editError, setEditError] = useState(null)

  const isAccepted = comment.comment_id === acceptedCommentId
  // 삭제된 대댓글은 아예 숨김 (삭제된 최상위 댓글은 대댓글이 있을 때만 자리 유지 → CommentList 에서 거름)
  const replies = (comment.replies || []).filter((r) => !r.is_deleted)

  async function handleLike() {
    if (liked) return
    try {
      setLikeCount(await likeComment(comment.comment_id))
      markLiked('comment', comment.comment_id)
      setLiked(true)
    } catch (err) {
      alert(err.message)
    }
  }

  async function handleEditSave(e) {
    e.preventDefault()
    if (!editContent.trim() || !editPassword) {
      setEditError('내용과 비밀번호를 입력해 주세요.')
      return
    }
    try {
      await updateComment(comment.comment_id, editPassword, editContent.trim())
      setEditing(false)
      onChanged()
    } catch (err) {
      setEditError(err.message)
    }
  }

  function startEdit() {
    setEditContent(comment.content)
    setEditPassword('')
    setEditError(null)
    setEditing(true)
  }

  return (
    <li className={`comment ${isAccepted ? 'is-accepted' : ''} ${comment.is_deleted ? 'is-deleted' : ''}`}>
      <div className="comment-head">
        {comment.is_deleted ? (
          <span className="post-meta">삭제된 댓글입니다.</span>
        ) : (
          <>
            <strong>{comment.author_name}</strong>
            {isAccepted && <span className="badge badge-resolved">✔ 채택된 답변</span>}
            <span className="post-meta">{formatDate(comment.created_at)}</span>
          </>
        )}
      </div>

      {!comment.is_deleted && (
        editing ? (
          <form className="comment-edit" onSubmit={handleEditSave}>
            <textarea value={editContent} onChange={(e) => setEditContent(e.target.value)} rows={3} maxLength={5000} />
            <div className="comment-form-row">
              <input type="password" value={editPassword} onChange={(e) => setEditPassword(e.target.value)} placeholder="댓글 비밀번호" autoFocus />
              <button type="button" onClick={() => setEditing(false)}>취소</button>
              <button type="submit" className="primary">저장</button>
            </div>
            {editError && <div className="error">{editError}</div>}
          </form>
        ) : (
          <>
            <p className="comment-content">{comment.content}</p>
            <div className="comment-actions">
              <button onClick={handleLike} disabled={liked} title={liked ? '이미 좋아요를 눌렀어요' : ''}>
                👍 {likeCount}
              </button>
              {!isReply && <button onClick={() => setReplying((v) => !v)}>답글</button>}
              <button onClick={startEdit}>수정</button>
              <button onClick={() => setModal('delete')}>삭제</button>
              {!isAccepted && <button onClick={() => setModal('accept')}>채택</button>}
            </div>
          </>
        )
      )}

      {replying && (
        <CommentForm
          postId={postId}
          parentId={comment.comment_id}
          onCreated={() => { setReplying(false); onChanged() }}
          onCancel={() => setReplying(false)}
        />
      )}

      {replies.length > 0 && (
        <ul className="replies">
          {replies.map((r) => (
            <CommentItem
              key={r.comment_id}
              comment={r}
              postId={postId}
              acceptedCommentId={acceptedCommentId}
              isReply
              onChanged={onChanged}
              onAccept={onAccept}
            />
          ))}
        </ul>
      )}

      <PasswordModal
        open={modal === 'delete'}
        title="댓글 삭제"
        description="댓글을 작성할 때 입력한 비밀번호를 입력하세요."
        confirmLabel="삭제"
        onConfirm={async (pw) => { await deleteComment(comment.comment_id, pw); onChanged() }}
        onClose={() => setModal(null)}
      />
      <PasswordModal
        open={modal === 'accept'}
        title="답변 채택"
        description="질문(게시글) 작성자만 채택할 수 있어요. 글 비밀번호를 입력하세요."
        confirmLabel="채택"
        onConfirm={(pw) => onAccept(comment.comment_id, pw)}
        onClose={() => setModal(null)}
      />
    </li>
  )
}
