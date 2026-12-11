// 작성/수정 페이지: /posts/new, /posts/:postId/edit
import { useParams } from 'react-router-dom'
import PostForm from '../components/post/PostForm.jsx'

export default function PostWritePage() {
  const { postId } = useParams()
  const mode = postId ? 'edit' : 'create'

  // TODO(D1):
  // - edit: location.state.password 없으면 상세 페이지로 돌려보내기
  //         fetchPost 로 기존 값 불러와서 initialValues 로
  // - submit: create → createPost → navigate(`/posts/${post.post_id}`)
  //           edit   → updatePost(postId, { password, ...values })

  return (
    <div>
      <h2>{mode === 'edit' ? '질문 수정' : '질문하기'}</h2>
      <PostForm mode={mode} initialValues={{}} onSubmit={() => {}} />
    </div>
  )
}
