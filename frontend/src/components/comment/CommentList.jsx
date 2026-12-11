// TODO(D1): 댓글 목록 + 대댓글 들여쓰기
// props: comments, acceptedCommentId, onChanged() ← 작성/삭제/채택 후 목록 새로고침
// - 채택된 댓글은 맨 위로 or 강조
export default function CommentList({ comments = [], acceptedCommentId, onChanged }) {
  return <div className="todo">TODO: CommentList ({comments.length}개)</div>
}
