// TODO(D1): 작성/수정 공용 폼
// props: initialValues, mode('create' | 'edit'), onSubmit(values)
// 필드: 카테고리 select, 작성자명, 비밀번호(create 일 때만), 제목, 내용 textarea, TagInput
// - 클라이언트 검증 (빈 값) 후 onSubmit
// TODO(D2): 제목 입력이 멈추면(debounce) fetchSimilarPosts 로 "비슷한 질문" 보여주기
export default function PostForm({ initialValues, mode, onSubmit }) {
  return <div className="todo">TODO: PostForm ({mode})</div>
}
