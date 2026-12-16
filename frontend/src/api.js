export async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `서버 오류 (${res.status})`)
  return data
}

export const emptyFilters = () => ({ players: null, korean: false, max_price: null, free_only: false, tags: '', exclude_tags: '' })

const splitTags = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)

// 화면 입력값(빈칸 = '') → API 형식
export function recommend(members, f) {
  return post('/api/recommend/party/', {
    members,
    filters: {
      players: f.players || null,
      korean: f.korean,
      max_price: f.max_price === '' ? null : f.max_price,
      free_only: f.free_only,
      tags: splitTags(f.tags),
      exclude_tags: splitTags(f.exclude_tags),
    },
  })
}

export const STATUS = {
  private: '프로필 비공개: 취향을 반영하지 못했어요',
  playtime_hidden: '플레이 시간 비공개: 보유 목록만 반영했어요',
}
