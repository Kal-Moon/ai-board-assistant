// 태그 입력: Enter 나 쉼표로 추가, x 로 삭제, 빈 입력에서 Backspace 면 마지막 태그 삭제
// props: value(string[]), onChange(string[]), max?
// 서버와 같은 규칙: 소문자, 중복 제거, 최대 10개, 50자
import { useState } from 'react'

const MAX_TAG_LEN = 50

export default function TagInput({ value = [], onChange, max = 10 }) {
  const [text, setText] = useState('')

  function addTag(raw) {
    const tag = raw.trim().replace(/^#/, '').toLowerCase()
    setText('')
    if (!tag || tag.length > MAX_TAG_LEN || value.includes(tag) || value.length >= max) return
    onChange([...value, tag])
  }

  function removeTag(tag) {
    onChange(value.filter((t) => t !== tag))
  }

  function handleKeyDown(e) {
    // 한글 조합 중 Enter 는 무시 (안 그러면 마지막 글자가 한 번 더 들어감)
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault() // Enter 가 폼 제출로 이어지지 않도록
      addTag(text)
    } else if (e.key === 'Backspace' && !text && value.length > 0) {
      removeTag(value[value.length - 1])
    }
  }

  return (
    <div className="tag-input">
      {value.map((t) => (
        <span key={t} className="tag">
          #{t}
          <button type="button" onClick={() => removeTag(t)} aria-label={`${t} 태그 삭제`}>×</button>
        </span>
      ))}
      <input
        value={text}
        onChange={(e) => setText(e.target.value.replace(',', ''))}
        onKeyDown={handleKeyDown}
        onBlur={() => text && addTag(text)} // 입력하다 다른 곳을 눌러도 추가
        placeholder={value.length >= max ? `태그는 최대 ${max}개` : '태그 입력 후 Enter'}
        disabled={value.length >= max}
      />
    </div>
  )
}
