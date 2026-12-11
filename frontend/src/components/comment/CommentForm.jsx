// TODO(D1): 댓글/대댓글 작성 폼
// props: postId, parentId(대댓글이면), onCreated()
// 필드: 작성자명, 비밀번호, 내용
// 팁: 작성자명은 localStorage 에 저장해서 다음에 자동 입력
export default function CommentForm({ postId, parentId, onCreated }) {
  return <div className="todo">TODO: CommentForm (post {postId}{parentId ? `, reply to ${parentId}` : ''})</div>
}
