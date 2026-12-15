// 글쓰기 화면의 "비슷한 질문" 목록
// props: items = [{ post_id, title, snippet, score }]
//        status = 'idle' | 'loading' | 'done'  (PostForm 의 검색 상태)
// - 결과가 있으면 목록 (다시 검색하는 동안에도 이전 목록을 그대로 둬서 깜빡이지 않게)
// - 결과가 없으면 검색 중/없음 안내 한 줄, idle(제목이 짧음/검색 실패)이면 아무것도 안 그림
// 링크는 새 탭으로 열어서 작성 중인 내용이 날아가지 않게 한다.
export default function SimilarPosts({ items, status }) {
  if (!items || items.length === 0) {
    if (status === 'loading') return <div className="similar-status">비슷한 질문 찾는 중...</div>
    if (status === 'done') return <div className="similar-status">게시판에 비슷한 질문이 없어요.</div>
    return null
  }

  return (
    <div className="similar-posts">
      <div className="similar-posts-head">혹시 이런 질문을 찾고 있나요?</div>
      <ul>
        {items.map((item) => (
          <li key={item.post_id}>
            <a href={`/posts/${item.post_id}`} target="_blank" rel="noreferrer">
              {item.title}
            </a>
            <span className="similar-score">{Math.round(item.score * 100)}%</span>
            <p className="similar-snippet">{item.snippet}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}
