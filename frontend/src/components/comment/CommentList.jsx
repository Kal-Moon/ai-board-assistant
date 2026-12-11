// 댓글 목록 + 대댓글 들여쓰기 (대댓글은 CommentItem 이 그림)
// props: comments, postId, acceptedCommentId, onChanged(), onAccept(commentId, password)
// - 채택된 댓글은 맨 위로
// - 삭제된 댓글은 대댓글이 남아 있을 때만 "삭제된 댓글입니다." 로 자리 유지
import CommentItem from './CommentItem.jsx'

export default function CommentList({ comments = [], postId, acceptedCommentId, onChanged, onAccept }) {
  const visible = comments
    .filter((c) => !c.is_deleted || c.replies.some((r) => !r.is_deleted))
    .sort((a, b) => (b.comment_id === acceptedCommentId) - (a.comment_id === acceptedCommentId))

  if (visible.length === 0) {
    return <div className="empty">아직 답변이 없습니다. 첫 답변을 남겨 주세요.</div>
  }

  return (
    <ul className="comment-list">
      {visible.map((c) => (
        <CommentItem
          key={c.comment_id}
          comment={c}
          postId={postId}
          acceptedCommentId={acceptedCommentId}
          onChanged={onChanged}
          onAccept={onAccept}
        />
      ))}
    </ul>
  )
}
