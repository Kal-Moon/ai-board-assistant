// 목록 페이지: /
import { useState } from 'react'
import CategoryTabs from '../components/common/CategoryTabs.jsx'
import PostListItem from '../components/post/PostListItem.jsx'
import Pagination from '../components/common/Pagination.jsx'

export default function PostListPage() {
  const [categoryId, setCategoryId] = useState(null)

  // TODO(D1):
  // 1. 상태: page, q(검색어), sort, tag, data({items, total_pages}), loading, error
  //    (선택) useSearchParams 로 URL 쿼리와 동기화 → 새로고침/뒤로가기에도 유지
  // 2. useEffect: [categoryId, page, q, sort, tag] 바뀌면 fetchPosts 호출
  // 3. 검색창 + 정렬 select(최신/조회/좋아요)
  // 4. 카테고리 바꾸면 page 를 1로

  return (
    <div>
      <CategoryTabs selectedId={categoryId} onSelect={setCategoryId} />
      <div className="todo">TODO: 검색창 / 정렬</div>
      <div className="todo">TODO: 게시글 목록 (PostListItem 반복)</div>
      <Pagination page={1} totalPages={1} onChange={() => {}} />
    </div>
  )
}
