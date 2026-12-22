import { post } from './api'

// 이 브라우저가 투표에서 쓰는 값: 투표하는 사람 (voter, name), 투표마다 내가 고른 것과, 내가 만든 투표의 주인 값 (owner)
const KEY = 'partypick.votes'
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {} } catch { return {} } }
const write = (v) => localStorage.setItem(KEY, JSON.stringify(v))
export const newId = () => crypto.randomUUID?.() ?? '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
  (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16))

export const me = () => { const v = read(); return { name: v.name || '' } }
export const mine = (token) => read()[token] || {}
const keep = (token, change) => { const v = read(); write({ ...v, [token]: { ...v[token], ...change } }) }

export async function createVote(title, app_ids) {
  const { data } = await post('/api/v1/votes', { title, app_ids })
  keep(data.token, { owner: data.owner, run: newId() })
  return `${location.origin}/vote/${data.token}`
}

export async function castVote(token, name, choices) {
  const v = read()
  const voter = v.voter || newId()
  write({ ...v, voter, name })
  const { data } = await post(`/api/v1/votes/${token}/ballot`, { voter, name, choices })
  keep(token, { choices })
  return data
}

// 정하면 홈의 "파티픽에서 많이 고르는 게임"에도 센다. 그쪽이 실패해도 투표 결과는 그대로다
export async function pickGame(token, app_id, before) {
  const { owner, run } = mine(token)
  const { data } = await post(`/api/v1/votes/${token}/pick`, { owner, app_id })
  const type = app_id ? 'final_pick' : 'final_pick_cancel'
  post('/api/v1/events', { type, run_id: run, app_id: app_id ?? before }).catch(() => {})
  return data
}
