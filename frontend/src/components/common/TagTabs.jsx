// 목록 상단 인기 태그 탭 (카테고리 대신 태그로 분류)
import { useEffect, useState } from 'react'
import { fetchPopularTags } from '../../api/tags'

export default function TagTabs({ selected, onSelect }) {
  const [tags, setTags] = useState([])
  const [error, setError] = useState(null)

  useEffect(() => {
    fetchPopularTags()
      .then(setTags)
      .catch((e) => setError(e.message))
  }, [])

  if (error) return <div className="error">{error}</div>

  return (
    <nav style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '12px 0' }}>
      <button onClick={() => onSelect('')} disabled={!selected}>전체</button>
      {tags.map((t) => (
        <button key={t.name} onClick={() => onSelect(t.name)} disabled={selected === t.name}>
          #{t.name} <span className="post-meta">{t.count}</span>
        </button>
      ))}
    </nav>
  )
}
