// sessionStorage 에 저장되는 useState
// - 새로고침해도 값이 남고, 탭을 닫으면 사라짐 (localStorage 는 탭을 닫아도 남음)
// - 값은 JSON 으로 저장 → 배열/객체도 그대로 쓸 수 있음
// 사용: const [open, setOpen] = useSessionState('qna_chat_open', false)
import { useEffect, useState } from 'react'

export default function useSessionState(key, initialValue) {
  // 처음 한 번만 저장된 값을 읽음 (useState 에 함수를 넘기면 첫 렌더에만 실행)
  const [value, setValue] = useState(() => {
    try {
      const saved = sessionStorage.getItem(key)
      return saved === null ? initialValue : JSON.parse(saved)
    } catch {
      return initialValue // 저장된 값이 깨졌으면 기본값으로
    }
  })

  // 값이 바뀔 때마다 저장 (저장 공간이 꽉 찼거나 브라우저가 막아도 화면은 계속 동작하게)
  useEffect(() => {
    try {
      sessionStorage.setItem(key, JSON.stringify(value))
    } catch {
      /* 저장만 못 할 뿐, 새로고침 전까지는 그대로 쓸 수 있음 */
    }
  }, [key, value])

  return [value, setValue]
}
