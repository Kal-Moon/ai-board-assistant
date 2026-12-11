// TODO(D1): 비로그인 게시판의 핵심 컴포넌트
// 글/댓글 수정·삭제·채택 전에 비밀번호를 입력받는 모달
// props: open, title("비밀번호 확인"), onConfirm(password), onClose
// - onConfirm 이 Promise 를 반환하면 실패 시 모달 안에 에러 메시지 표시 (e.message)
export default function PasswordModal({ open, title, onConfirm, onClose }) {
  if (!open) return null
  return <div className="todo">TODO: PasswordModal - {title}</div>
}
