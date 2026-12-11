// 목록 한 줄: [카테고리] [해결됨] 제목 [댓글수] / 작성자 · 날짜 · 조회 · 좋아요 / #태그
import { Link } from 'react-router-dom'
import { formatDate } from '../../utils/format.js'

// onTagClick(tag): 태그를 누르면 목록 페이지가 그 태그로 필터
export default function PostListItem({ post, onTagClick }) {
  return (
    <li className="post-item">
      <div className="post-item-head">
        <span className="badge">{post.category.name}</span>
        {post.is_resolved && <span className="badge badge-resolved">해결됨</span>}
        <Link to={`/posts/${post.post_id}`} className="post-item-title">{post.title}</Link>
        {post.comment_count > 0 && <span className="comment-count">[{post.comment_count}]</span>}
      </div>

      <div className="post-meta">
        {post.author_name} · {formatDate(post.created_at)} · 조회 {post.view_count} · 좋아요 {post.like_count}
      </div>

      {post.tags.length > 0 && (
        <div className="tags">
          {post.tags.map((t) => (
            <button key={t} type="button" className="tag" onClick={() => onTagClick(t)}>#{t}</button>
          ))}
        </div>
      )}
    </li>
  )
}
