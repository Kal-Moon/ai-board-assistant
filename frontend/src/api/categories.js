// ★ 완성된 예시: 다른 api 파일도 이 형태로
import client from './client'

export async function fetchCategories() {
  const res = await client.get('/categories')
  return res.data.items // [{category_id, name}]
}
