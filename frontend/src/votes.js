import { post } from './api'

// 이 브라우저가 투표에서 쓰는 값: 투표하는 사람 (voter, name), 투표마다 내가 고른 것과, 내가 만든 투표의 주인 값 (owner)
const KEY = 'partypick.votes'
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {} } catch { return {} } }
const write = (v) => localStorage.setItem(KEY, JSON.stringify(v))
export const newId = () => crypto.randomUUID?.() ?? '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
  (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16))

export const me = () => { const v = read(); return { name: v.name || '' } }
// 12/23: 이름을 아직 안 넣었으면 내 스팀 닉네임을 기본으로 둔다
export const defaultName = (n) => { const v = read(); if (!v.name && n) write({ ...v, name: n }) }
export const mine = (token) => read()[token] || {}
const keep = (token, change) => { const v = read(); write({ ...v, [token]: { ...v[token], ...change } }) }

const KEEP = 7 * 86400_000 // 서버도 7일 뒤 닫는다

// 투표를 시작한다 → token. 로그인했으면 members (steamid64)의 계정에도 보인다
export async function createVote(title, app_ids, members) {
  const { data } = await post('/api/v1/votes', { title, app_ids, members })
  keep(data.token, { owner: data.owner, run: newId(), title, at: Date.now() })
  return data.token
}

// 다른 기기에서 시작한 내 투표도 여기서 정할 수 있게 주인 값을 받아 둔다
export const keepOwner = (token, owner) => mine(token).owner || keep(token, { owner, run: newId() })
export const hideVote = (token) => keep(token, { hidden: true })
// 이 브라우저에서 시작한 투표 (비회원도 다시 찾을 수 있게)
export const localVotes = () => Object.entries(read()).filter(([, v]) => v?.at > Date.now() - KEEP).map(([token, v]) => ({ token, title: v.title, mine: true }))

// 투표 화면에 갔다가 돌아오면 보던 추천을 그대로 보여 준다 (새로고침하면 사라짐)
export const kept = { value: null }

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
