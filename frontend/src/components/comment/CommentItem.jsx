// TODO(D1): 댓글 하나
// - 작성자 · 날짜 · 좋아요 버튼 · [답글] [수정] [삭제] [채택]
// - 수정/삭제/채택 클릭 → PasswordModal
// - 삭제된 댓글(is_deleted) 이면 "삭제된 댓글입니다." 회색 표시, 버튼 숨김
// - author_name 이 "AI 도우미" 면 🤖 배지 (D3)
export default function CommentItem({ comment, isAccepted, onChanged }) {
  return <div className="todo">TODO: CommentItem #{comment?.comment_id}</div>
}
