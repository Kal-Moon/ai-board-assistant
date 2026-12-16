// 작성/수정 공용 폼
// props: initialValues, mode('create' | 'edit'), onSubmit(values) → Promise (실패하면 폼에 에러 표시), onCancel?
// 필드: 작성자명(create 만), 비밀번호(create 만), 제목, 내용, 태그
// 제목에서 Enter 를 누르거나 "비슷한 질문 찾기" 버튼을 누르면 fetchSimilarPosts 로 "비슷한 질문" 보여주기
// (예전엔 타이핑이 멈출 때마다 자동 검색했지만, 그때마다 임베딩 API 를 불러서 요청이 너무 많아 수동으로 바꿈)
import { useRef, useState } from 'react'
import { fetchSimilarPosts } from '../../api/agent'
import { getSavedAuthor } from '../../utils/storage'
import TagInput from '../common/TagInput.jsx'
import SimilarPosts from './SimilarPosts.jsx'

const MAX_TITLE_LEN = 200
const MIN_PASSWORD_LEN = 4
const SIMILAR_MIN_LEN = 5 // 너무 짧은 제목은 검색해도 의미 없음

export default function PostForm({ initialValues = {}, mode, onSubmit, onCancel }) {
  const isEdit = mode === 'edit'
  const [values, setValues] = useState(() => ({
    author_name: initialValues.author_name ?? getSavedAuthor(),
    password: '',
    title: initialValues.title ?? '',
    content: initialValues.content ?? '',
    tags: initialValues.tags ?? [],
  }))
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [similar, setSimilar] = useState([])
  // 'idle': 검색 안 함(제목이 짧음/실패) | 'loading': 검색 중 | 'done': 검색 끝 (결과가 0개일 수도 있음)
  // → 결과가 없을 때 "검색 중"인지 "비슷한 글이 없는지" 구분해서 보여주려고 따로 둔다
  const [similarStatus, setSimilarStatus] = useState('idle')

  const requestIdRef = useRef(0)       // 마지막 요청 번호: 늦게 온 옛 응답이 새 결과를 덮어쓰지 않게
  const lastQueryRef = useRef(null)    // 마지막으로 검색에 성공한 제목: 같은 제목으로 또 누르면 API 안 부름

  // Enter / 버튼으로만 호출 → 사용자가 원할 때 한 번만 임베딩 요청
  function searchSimilar() {
    const query = values.title.trim()
    if (query.length < SIMILAR_MIN_LEN) {
      setSimilar([])
      setSimilarStatus('idle')
      lastQueryRef.current = null
      return
    }
    if (query === lastQueryRef.current || similarStatus === 'loading') return

    const requestId = ++requestIdRef.current
    setSimilarStatus('loading')
    fetchSimilarPosts(query, { exclude: initialValues.post_id })
      .then((items) => {
        if (requestId !== requestIdRef.current) return
        setSimilar(items)
        setSimilarStatus('done')
        lastQueryRef.current = query
      })
      .catch(() => {
        if (requestId !== requestIdRef.current) return
        setSimilar([]) // 추천은 부가 기능이라 실패하면 안내 없이 조용히 숨김
        setSimilarStatus('idle')
      })
  }

  // 제목에서 Enter: 폼 제출 대신 비슷한 질문 검색
  function handleTitleKeyDown(e) {
    if (e.key !== 'Enter') return
    e.preventDefault()
    if (e.nativeEvent.isComposing) return // 한글 조합 중 Enter 는 글자 확정용이라 무시 (안 그러면 두 번 검색됨)
    searchSimilar()
  }

  // 입력 하나 바꾸기: set('title')(e) 형태로 onChange 에 연결
  const set = (key) => (e) => setValues((v) => ({ ...v, [key]: e.target.value }))

  // 서버에서도 검증하지만, 보내기 전에 한 번 걸러서 바로 알려줌
  function validate() {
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
        <div className="title-row">
          <input
            value={values.title}
            onChange={set('title')}
            onKeyDown={handleTitleKeyDown}
            maxLength={MAX_TITLE_LEN}
            placeholder="무엇이 궁금한가요? (Enter 로 비슷한 질문 찾기)"
          />
          <button
            type="button"
            onClick={searchSimilar}
            disabled={similarStatus === 'loading' || values.title.trim().length < SIMILAR_MIN_LEN}
          >
            비슷한 질문 찾기
          </button>
        </div>
      </label>

      <SimilarPosts items={similar} status={similarStatus} />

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
