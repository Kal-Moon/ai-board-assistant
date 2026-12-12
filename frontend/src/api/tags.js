import client from './client'

// 많이 쓰인 태그 순 → [{name, count}]
export async function fetchPopularTags(limit = 15) {
  const res = await client.get('/tags', { params: { limit } })
  return res.data.items
}
