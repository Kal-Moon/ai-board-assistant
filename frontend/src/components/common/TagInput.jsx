// TODO(D1): 태그 입력 (Enter 나 쉼표로 추가, x 로 삭제)
// props: value(string[]), onChange(string[])
export default function TagInput({ value = [], onChange }) {
  return <div className="todo">TODO: TagInput [{value.join(', ')}]</div>
}
