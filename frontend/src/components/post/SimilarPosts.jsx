// 글쓰기 화면의 "비슷한 질문" 목록
// props: items = [{ post_id, title, snippet, score }]  (비어 있으면 아무것도 안 그림)
// 링크는 새 탭으로 열어서 작성 중인 내용이 날아가지 않게 한다.
export default function SimilarPosts({ items }) {
  if (!items || items.length === 0) return null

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
