// TODO(D1, 선택): 로딩/에러/데이터 상태를 묶는 공통 훅
// const { data, loading, error, reload } = useAsync(() => fetchPost(id), [id])
export default function useAsync(asyncFn, deps = []) {
  // useState 3개(data, loading, error) + useEffect 로 asyncFn 실행
  return { data: null, loading: false, error: null, reload: () => {} }
}
