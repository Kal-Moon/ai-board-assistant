// 목록 페이지: /
// 필터 상태(카테고리, 페이지, 검색어, 정렬, 태그)는 URL 쿼리에 둔다
// → 새로고침, 뒤로가기, 링크 공유해도 같은 목록이 보임  (예: /?category_id=2&sort=likes&page=3)
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { fetchPosts } from '../api/posts'
import CategoryTabs from '../components/common/CategoryTabs.jsx'
import PostListItem from '../components/post/PostListItem.jsx'
import Pagination from '../components/common/Pagination.jsx'

const PAGE_SIZE = 20
const SORT_OPTIONS = [
  { value: 'latest', label: '최신순' },
  { value: 'views', label: '조회순' },
  { value: 'likes', label: '좋아요순' },
]

export default function PostListPage() {
  // 1. URL 쿼리 → 현재 필터 값
  const [searchParams, setSearchParams] = useSearchParams()
  const categoryId = searchParams.get('category_id') ? Number(searchParams.get('category_id')) : null
  const page = Number(searchParams.get('page')) || 1
  const q = searchParams.get('q') || ''
  const sort = searchParams.get('sort') || 'latest'
  const tag = searchParams.get('tag') || ''

  // 검색창 입력값 (엔터/검색 버튼을 눌러야 URL 의 q 에 반영)
  const [keyword, setKeyword] = useState(q)
  useEffect(() => setKeyword(q), [q]) // 뒤로가기로 q 가 바뀌면 입력창도 맞춤

  const [data, setData] = useState(null) // { items, total, page, size, total_pages }
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  // 2. 필터가 바뀔 때마다 목록 다시 불러오기
  useEffect(() => {
    let ignore = false // 응답이 늦게 온 이전 요청이 최신 결과를 덮어쓰지 않도록
    setLoading(true)
    setError(null)
    fetchPosts({
      category_id: categoryId ?? undefined,
      tag: tag || undefined,
      q: q || undefined,
      sort,
      page,
      size: PAGE_SIZE,
    })
      .then((result) => { if (!ignore) setData(result) })
      .catch((e) => { if (!ignore) setError(e.message) })
      .finally(() => { if (!ignore) setLoading(false) })
    return () => { ignore = true }
  }, [categoryId, tag, q, sort, page])

  // URL 쿼리 갱신. 빈 값은 지우고, page 를 직접 주지 않으면 1페이지로 (필터가 바뀌면 처음부터)
  function updateParams(changes) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries({ page: undefined, ...changes })) {
      if (value === undefined || value === null || value === '') next.delete(key)
      else next.set(key, String(value))
    }
    setSearchParams(next)
  }

  function handleSearch(e) {
    e.preventDefault() // form 기본 동작(페이지 새로고침) 막기
    updateParams({ q: keyword.trim() })
  }

  function handlePageChange(nextPage) {
    updateParams({ page: nextPage })
    window.scrollTo(0, 0)
  }

  return (
    <div>
      <CategoryTabs selectedId={categoryId} onSelect={(id) => updateParams({ category_id: id })} />

      {/* 3. 검색창 + 정렬 */}
      <div className="list-toolbar">
        <form onSubmit={handleSearch} className="search-form">
          <input
            type="search"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="제목, 내용 검색"
          />
          <button type="submit">검색</button>
        </form>
        <select value={sort} onChange={(e) => updateParams({ sort: e.target.value })}>
          {SORT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>

      {/* 적용 중인 태그/검색 필터 (✕ 로 해제) */}
      {(tag || q) && (
        <div className="active-filters">
          {tag && <button className="tag" onClick={() => updateParams({ tag: '' })}>#{tag} ✕</button>}
          {q && <button className="tag" onClick={() => updateParams({ q: '' })}>"{q}" ✕</button>}
          {data && <span className="post-meta">{data.total}개</span>}
        </div>
      )}

      {/* 4. 목록 (로딩 / 에러 / 빈 목록 / 데이터) */}
      {error ? (
        <div className="error">{error}</div>
      ) : !data ? (
        <div className="empty">불러오는 중...</div>
      ) : data.items.length === 0 ? (
        <div className="empty">게시글이 없습니다.</div>
      ) : (
        // 다시 불러오는 동안엔 이전 목록을 흐리게 유지 (깜빡임 방지)
        <ul className="post-list" style={{ opacity: loading ? 0.5 : 1 }}>
          {data.items.map((post) => (
            <PostListItem key={post.post_id} post={post} onTagClick={(t) => updateParams({ tag: t })} />
          ))}
        </ul>
      )}

      {data && <Pagination page={page} totalPages={data.total_pages} onChange={handlePageChange} />}
    </div>
  )
}
