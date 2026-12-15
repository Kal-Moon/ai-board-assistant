// 작성/수정 페이지: /posts/new, /posts/:postId/edit
// 수정은 상세 페이지에서 비밀번호 확인 후 { password, post } 를 state 로 받아서 들어온다
// (주소창에 /edit 를 직접 치고 들어오면 state 가 없으므로 상세 페이지로 돌려보냄)
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { createPost, updatePost } from '../api/posts'
import { saveAuthor } from '../utils/storage'
import PostForm from '../components/post/PostForm.jsx'

export default function PostWritePage() {
  const { postId } = useParams()
  const mode = postId ? 'edit' : 'create'
  const navigate = useNavigate()
  const { state } = useLocation()

  if (mode === 'edit' && (!state?.password || !state?.post)) {
    return <Navigate to={`/posts/${postId}`} replace />
  }

  const post = state?.post
  // post_id: PostForm 이 "비슷한 질문" 검색에서 자기 글을 빼는 데 씀 (exclude)
  const initialValues = post
    ? { post_id: post.post_id, title: post.title, content: post.content, tags: post.tags }
    : {}

  // 실패하면 throw → PostForm 이 에러를 표시
  async function handleSubmit(values) {
    if (mode === 'create') {
      const created = await createPost(values)
      saveAuthor(values.author_name)
      navigate(`/posts/${created.post_id}`, { replace: true }) // 뒤로가기 시 작성 폼으로 안 돌아오게
    } else {
      const { title, content, tags } = values
      await updatePost(postId, { password: state.password, title, content, tags })
      navigate(`/posts/${postId}`, { replace: true })
    }
  }

  return (
    <div>
      <h2>{mode === 'edit' ? '질문 수정' : '질문하기'}</h2>
      <PostForm
        key={postId ?? 'new'}
        mode={mode}
        initialValues={initialValues}
        onSubmit={handleSubmit}
        onCancel={() => navigate(-1)}
      />
    </div>
  )
}
