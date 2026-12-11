// 작성/수정 공용 폼
// props: initialValues, mode('create' | 'edit'), onSubmit(values) → Promise (실패하면 폼에 에러 표시), onCancel?
// 필드: 카테고리, 작성자명(create 만), 비밀번호(create 만), 제목, 내용, 태그
// TODO(D2): 제목 입력이 멈추면(debounce) fetchSimilarPosts 로 "비슷한 질문" 보여주기
import { useEffect, useState } from 'react'
import { fetchCategories } from '../../api/categories'
import { getSavedAuthor } from '../../utils/storage'
import TagInput from '../common/TagInput.jsx'

const MAX_TITLE_LEN = 200
const MIN_PASSWORD_LEN = 4

export default function PostForm({ initialValues = {}, mode, onSubmit, onCancel }) {
  const isEdit = mode === 'edit'
  const [values, setValues] = useState(() => ({
    category_id: initialValues.category_id ?? '',
    author_name: initialValues.author_name ?? getSavedAuthor(),
    password: '',
    title: initialValues.title ?? '',
    content: initialValues.content ?? '',
    tags: initialValues.tags ?? [],
  }))
  const [categories, setCategories] = useState([])
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    fetchCategories().then(setCategories).catch((e) => setError(e.message))
  }, [])

  // 입력 하나 바꾸기: set('title')(e) 형태로 onChange 에 연결
  const set = (key) => (e) => setValues((v) => ({ ...v, [key]: e.target.value }))

  // 서버에서도 검증하지만, 보내기 전에 한 번 걸러서 바로 알려줌
  function validate() {
    if (!values.category_id) return '카테고리를 선택해 주세요.'
    if (!isEdit && !values.author_name.trim()) return '작성자를 입력해 주세요.'
    if (!isEdit && values.password.length < MIN_PASSWORD_LEN) return `비밀번호는 ${MIN_PASSWORD_LEN}자 이상이어야 합니다.`
    if (!values.title.trim()) return '제목을 입력해 주세요.'
    if (values.title.trim().length > MAX_TITLE_LEN) return `제목은 ${MAX_TITLE_LEN}자 이하로 입력해 주세요.`
    if (!values.content.trim()) return '내용을 입력해 주세요.'
    return null
  }

  async function handleSubmit(e) {
    e.preventDefault()
    const message = validate()
    if (message) {
      setError(message)
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await onSubmit({
        category_id: Number(values.category_id),
        author_name: values.author_name.trim(),
        password: values.password,
        title: values.title.trim(),
        content: values.content.trim(),
        tags: values.tags,
      })
    } catch (err) {
      setError(err.message)
      setSubmitting(false)
    }
  }

  return (
    <form className="post-form" onSubmit={handleSubmit}>
      <label>
        카테고리
        <select value={values.category_id} onChange={set('category_id')}>
          <option value="">선택하세요</option>
          {categories.map((c) => <option key={c.category_id} value={c.category_id}>{c.name}</option>)}
        </select>
      </label>

      {!isEdit && (
        <div className="form-row">
          <label>
            작성자
            <input value={values.author_name} onChange={set('author_name')} maxLength={50} />
          </label>
          <label>
            비밀번호
            <input type="password" value={values.password} onChange={set('password')} placeholder="수정/삭제할 때 필요해요 (4자 이상)" />
          </label>
        </div>
      )}

      <label>
        제목
        <input value={values.title} onChange={set('title')} maxLength={MAX_TITLE_LEN} placeholder="무엇이 궁금한가요?" />
      </label>

      <label>
        내용
        <textarea value={values.content} onChange={set('content')} rows={12} placeholder="상황, 시도해 본 것, 에러 메시지를 적어 주면 답변 받기 쉬워요." />
      </label>

      <label>
        태그
        <TagInput value={values.tags} onChange={(tags) => setValues((v) => ({ ...v, tags }))} />
      </label>

      {error && <div className="error">{error}</div>}

      <div className="form-actions">
        {onCancel && <button type="button" onClick={onCancel}>취소</button>}
        <button type="submit" className="primary" disabled={submitting}>
          {submitting ? '저장 중...' : isEdit ? '수정 완료' : '질문 등록'}
        </button>
      </div>
    </form>
  )
}
