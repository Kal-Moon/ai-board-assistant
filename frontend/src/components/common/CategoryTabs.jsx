// ★ 완성된 예시: API 호출 + 로딩/에러 처리 + props 로 선택값 올려보내기
import { useEffect, useState } from 'react'
import { fetchCategories } from '../../api/categories'

export default function CategoryTabs({ selectedId, onSelect }) {
  const [categories, setCategories] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    fetchCategories()
      .then(setCategories)
      .catch((e) => setError(e.message))
  }, [])

  if (error) return <div className="error">{error}</div>

  return (
    <nav style={{ display: 'flex', gap: 8, margin: '12px 0' }}>
      <button onClick={() => onSelect(null)} disabled={selectedId == null}>전체</button>
      {categories.map((c) => (
        <button
          key={c.category_id}
          onClick={() => onSelect(c.category_id)}
          disabled={selectedId === c.category_id}
        >
          {c.name}
        </button>
      ))}
    </nav>
  )
}
