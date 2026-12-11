// 이전/다음 + 현재 페이지 주변 번호 최대 5개
// props: page, totalPages, onChange(page)
const WINDOW = 5

export default function Pagination({ page, totalPages, onChange }) {
  if (totalPages <= 1) return null

  // 현재 페이지가 가운데 오도록, 끝에서는 앞으로 당겨서 항상 최대 5개
  const start = Math.max(1, Math.min(page - Math.floor(WINDOW / 2), totalPages - WINDOW + 1))
  const end = Math.min(totalPages, start + WINDOW - 1)
  const pages = []
  for (let p = start; p <= end; p++) pages.push(p)

  return (
    <nav className="pagination">
      <button onClick={() => onChange(page - 1)} disabled={page <= 1}>이전</button>
      {pages.map((p) => (
        <button
          key={p}
          onClick={() => onChange(p)}
          className={p === page ? 'active' : ''}
          aria-current={p === page ? 'page' : undefined}
        >
          {p}
        </button>
      ))}
      <button onClick={() => onChange(page + 1)} disabled={page >= totalPages}>다음</button>
    </nav>
  )
}
