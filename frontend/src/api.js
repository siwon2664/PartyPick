import { onUnmounted, ref, watch } from 'vue'

async function request(url, options) {
  const res = await fetch(url, options)
  const data = await res.json().catch(() => ({}))
  // 추천 API는 {error: "문구"}, /api/v1은 {error: {code, message}}
  if (!res.ok) throw Object.assign(new Error(data.error?.message || data.error || `서버 오류 (${res.status})`), { status: res.status })
  return data
}

export const get = (url) => request(url)

// Django가 준 CSRF 쿠키를 헤더로 돌려보낸다 (로그인 API가 확인함. 추천 API는 확인하지 않음)
const csrf = () => document.cookie.match(/(?:^|; )csrftoken=([^;]*)/)?.[1] ?? ''

const send = (method) => (url, body) => request(url, {
  method,
  headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
  body: JSON.stringify(body ?? {}),
})
export const post = send('POST')
export const patch = send('PATCH')

export const del = (url) => request(url, { method: 'DELETE', headers: { 'X-CSRFToken': csrf() } })

// 주소별 마지막 응답. 화면에 다시 들어오면 이걸 먼저 보여 주고 뒤에서 새로 받는다 (메뉴를 옮겨도 깜빡이지 않게)
const last = new Map()

// 주소를 1분마다 다시 불러온다 (서버 값이 1분마다 바뀜). 주소가 바뀌면 바로 부르고, 늦게 온 옛 응답은 버린다
export function useLive(url, every = 60_000) {
  const data = ref(null)
  const error = ref('')
  let seq = 0
  let gone = '' // 12/23: 404 (없는 투표 등)를 받은 주소는 주기적으로 다시 묻지 않는다
  async function load() {
    const n = ++seq
    const u = url()
    try {
      const d = await get(u)
      last.set(u, d)
      if (n === seq) [data.value, error.value] = [d, '']
    } catch (e) {
      if (e.status === 404) gone = u
      if (n === seq) error.value = e.message
    }
  }
  watch(url, (u) => { data.value = last.get(u) ?? null; load() }, { immediate: true })
  // 안 보이는 동안은 쉬고, 다시 보이면 다음 차례를 기다리지 않고 바로 부른다
  const tick = () => document.hidden || url() === gone || load()
  const timer = setInterval(tick, every)
  document.addEventListener('visibilitychange', tick)
  onUnmounted(() => { seq++; clearInterval(timer); document.removeEventListener('visibilitychange', tick) })
  return { data, error, load }
}

// null(모름)은 '-', 0은 0으로 보여 준다
export const num = (v) => (v == null ? '-' : v.toLocaleString())
export const clock = (iso) => (iso ? iso.slice(11, 16) : '-')
export const won = (v) => (v == null ? '가격 확인 중' : v === 0 ? '무료' : `${v.toLocaleString()}원`)
export const BASELINE = { '1h': '최근 1시간 평균', '3d': '3일 평균' }

export const emptyFilters = () => ({ players: null, korean: false, max_price: null, free_only: false, tags: '', exclude_tags: '' })

const splitTags = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)

// 걸린 조건을 칩 글자로 (상태 패널, 조건이 바뀌었을 때 안내)
export const filterChips = (f) => [
  f.players && `${f.players}인`,
  f.max_price != null && f.max_price !== '' && `${won(f.max_price)} 이하`,
  f.free_only && '무료만',
  f.korean && '한국어',
  ...splitTags(f.tags).map((t) => `+${t}`),
  ...splitTags(f.exclude_tags).map((t) => `−${t}`),
].filter(Boolean)

// 조건의 인원과 넣은 사람 수가 다를 때 안내
export function crewNote(players, count) {
  if (!players || !count || players === count) return ''
  return players > count ? `조건은 ${players}명인데 ${count}명만 넣었어요. 나머지 ${players - count}명은 취향 없이 추천돼요.`
    : `조건은 ${players}명인데 ${count}명을 넣었어요. ${count}명이 할 수 있는 게임으로 찾아요.`
}

// 스팀 정보의 99명, 1000명 이상은 실제 인원이 아니라 '제한 없음' 표시다 (CS2 99)
export const maxPlayers = (n, unit = '명') => (n === 99 || n >= 1000 ? '여럿이' : `최대 ${n}${unit}`)

// 화면 입력값(빈칸 = '') → API 형식
export function recommend(members, f, skip = []) {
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
    exclude_apps: skip, // "빼고 다시 추천"에서 뺀 게임
    reasons: 'later', // 추천을 먼저 받고 이유는 /reasons/에서 따로 받는다
  })
}

export const STATUS = {
  private: '프로필 비공개: 취향을 반영하지 못했어요',
  playtime_hidden: '플레이 시간 비공개: 보유 목록만 반영했어요',
}

// 급상승 줄 이름 아래 한 줄: 상태마다 근거 값만, 없는 값(null·방송 없는 0)은 뺀다
export function trendLine(t) {
  const v = t.viewers_now ? `시청자 ${num(t.viewers_now)}명` : null
  const p = t.players_now != null ? `동접 ${num(t.players_now)}명` : null
  const c = t.channels_now != null ? `방송 ${num(t.channels_now)}개` : null
  const parts = { hot: [v, p], stream: [v, c], players: [p] }[t.status] ?? [v, p]
  return parts.filter(Boolean).join(' · ')
}

// 분당 채팅 등급 (12/22). 숫자만으로는 와닿지 않아서 등급으로 보여 준다. 기준은 고정값이고 화면에 그대로 적는다.
// 12/22 Twitch 표본 101개 게임 기준 중앙값 15, 상위 10% 105, 상위 5% 187개 🔸
export const CHAT_LEVELS = [
  { min: 200, label: '폭주', cls: 'c4', range: '200개 이상' },
  { min: 50, label: '활발', cls: 'c3', range: '50~199개' },
  { min: 10, label: '보통', cls: 'c2', range: '10~49개' },
  { min: 0, label: '조용', cls: 'c1', range: '10개 미만' },
]
export const chatLevel = (v) => (v == null ? null : CHAT_LEVELS.find((l) => v >= l.min))

// 12/22 새 디자인: 큰 수는 '만' 단위로 줄인다 (9.4만, 1,284만). 1만 미만은 그대로, null은 '-'
export const short = (v) => {
  if (v == null) return '-'
  if (v < 10000) return v.toLocaleString()
  const m = v / 10000
  return `${m < 100 ? m.toFixed(1).replace(/\.0$/, '') : Math.round(m).toLocaleString()}만`
}
// 스팀 이미지 후보: 배너용 가로 큰 그림 (library_hero), 세로 포스터 (library_600x900).
// 새 게임은 이 주소에 없어서 서버에 물어보고 (art), 그래도 없으면 작은 대표 이미지 (460×215)로
const art = (g, kind) => g?.app_id && `/api/v1/games/${g.app_id}/art/${kind}`
const STEAM_IMG = 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps'
export const heroImg = (g) => [g?.app_id && `${STEAM_IMG}/${g.app_id}/library_hero.jpg`, art(g, 'hero'), g?.header_image].filter(Boolean)
export const headerImg = (g) => [g?.header_image, g?.app_id && `${STEAM_IMG}/${g.app_id}/header.jpg`].filter(Boolean)
export const posterImg = (g) => [g?.app_id && `${STEAM_IMG}/${g.app_id}/library_600x900.jpg`, art(g, 'poster'), g?.header_image].filter(Boolean)
export const PLATFORM_NAMES = { twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
