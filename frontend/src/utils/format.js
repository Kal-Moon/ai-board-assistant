// 서버는 UTC 시간을 시간대 표시 없이 보냄 ("2026-12-11T13:00:19")
// → UTC 로 해석해서 "방금 전", "3분 전", "5시간 전", "2일 전", 일주일 넘으면 "2026.12.11"
const MINUTE = 60 * 1000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

function parseUtc(isoString) {
  // 끝에 Z 나 +09:00 같은 시간대가 없으면 UTC 로 간주
  const hasTimezone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(isoString)
  return new Date(hasTimezone ? isoString : `${isoString}Z`)
}

export function formatDate(isoString) {
  if (!isoString) return ''
  const date = parseUtc(isoString)
  const diff = Date.now() - date.getTime()

  if (diff < MINUTE) return '방금 전'
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)}분 전`
  if (diff < DAY) return `${Math.floor(diff / HOUR)}시간 전`
  if (diff < 7 * DAY) return `${Math.floor(diff / DAY)}일 전`

  // 한국 시간 기준 날짜 (ko-KR 은 "2026. 12. 11." 형태라 직접 조립)
  const parts = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(date)
  const get = (type) => parts.find((p) => p.type === type).value
  return `${get('year')}.${get('month')}.${get('day')}`
}
