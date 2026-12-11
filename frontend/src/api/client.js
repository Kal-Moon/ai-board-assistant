// axios 인스턴스 (완성)
// 모든 API 호출은 이 client 를 통해서 → baseURL, 에러 처리를 한 곳에서
import axios from 'axios'

const client = axios.create({
  baseURL: '/api', // vite proxy 가 Flask 로 넘겨줌
  headers: { 'Content-Type': 'application/json' },
})

// 백엔드 에러 응답 {error, message} → err.message 로 바로 쓸 수 있게 통일
client.interceptors.response.use(
  (res) => res,
  (err) => {
    const data = err.response?.data
    const wrapped = new Error(data?.message || '네트워크 오류가 발생했습니다.')
    wrapped.code = data?.error
    wrapped.status = err.response?.status
    return Promise.reject(wrapped)
  },
)

export default client
