<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { account, loadAccount } from '../account'
import { crewNote, emptyFilters, filterChips, get, heroImg, post, recommend, STATUS, useLive } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import GameImg from '../components/GameImg.vue'
import PartyHud from '../components/PartyHud.vue'
import { withNames } from '../names'
import { useRoute, useRouter } from 'vue-router'
import { createVote, defaultName, kept } from '../votes'
import { changeParty, openedId, refreshParties, saveParty, starter, wanted } from '../parties'

// 한 화면에서: 1명이면 개인 추천, 2명 이상이면 파티 추천. 서버도 같은 API에서 1명일 때 개인 정보를 덧붙인다
const MAX_MEMBERS = 8
const members = ref([''])
// 로그인해서 스팀 프로필을 등록했으면 첫 칸 '나'에 넣어 둔다 (비어 있을 때만, 고쳐 써도 됨)
loadAccount().then(() => {
  const mine = account.value?.steam_profile
  if (mine && !members.value[0].trim()) members.value[0] = mine
})
const filters = ref(emptyFilters())
const formKey = ref(0) // 올리면 조건 칸을 새로 그려서 써 둔 문장과 안내를 비운다

// 12/22 시험: 넣은 스팀 ID와 조건을 이 브라우저에만 기억했다가 다음에 채운다 (서버로 보내지 않음)
const SAVED = 'partypick.party'
function restore() {
  try {
    const s = JSON.parse(localStorage.getItem(SAVED) || 'null')
    if (s?.members?.length) members.value = s.members.slice(0, MAX_MEMBERS)
    if (s?.filters) filters.value = { ...emptyFilters(), ...s.filters }
  } catch { /* 깨진 값은 무시 */ }
  const mine = account.value?.steam_profile
  if (mine && !members.value[0]?.trim()) members.value[0] = mine
  watch([members, filters], () => localStorage.setItem(SAVED, JSON.stringify({ members: members.value, filters: filters.value })), { deep: true })
}
function forget() {
  localStorage.removeItem(SAVED)
  members.value = [account.value?.steam_profile || '']
  filters.value = emptyFilters()
  partyName.value = ''
  formKey.value++
}

// 게임 상세의 "이런 게임으로 파티 추천": /party?tags=협동,생존
const route = useRoute()
function fromGame() {
  if (typeof route.query.tags === 'string') filters.value = { ...emptyFilters(), tags: route.query.tags }
}

// 순서대로: 기억해 둔 값 → 홈에서 넣은 내 스팀 ID → 게임 상세에서 고른 태그 → 투표에서 돌아왔거나 목록에서 누른 파티
onMounted(() => {
  if (account.value) refreshParties()
  restore()
  if (starter.value) [members.value[0], starter.value] = [starter.value, '']
  fromGame()
  reopen()
  openWanted()
})
const result = ref(null)
const loading = ref(false)
const error = ref('')

// '+ 친구 추가'를 누르면 새 칸에 바로 쓸 수 있게 커서를 옮긴다
const memberBox = ref(null)
async function addMember() {
  members.value.push('')
  await nextTick()
  ;[...(memberBox.value?.querySelectorAll('input') || [])].at(-1)?.focus()
}
const people = computed(() => members.value.filter((m, i) => m.trim() && !repeated(i)).map((m) => m.trim())) // 빈 칸과 겹친 사람은 뺀다
const filled = computed(() => people.value.length)
const solo = computed(() => result.value?.members.length === 1)
const who = (i) => (i === 0 ? '나' : `친구 ${i}`)

// 결과 제목 위 작은 글: '셋에게 맞는 게임 10개'
const COUNT = ['', '나에게', '둘에게', '셋에게', '넷에게', '다섯에게', '여섯에게', '일곱에게', '여덟에게']
const forWhom = computed(() => COUNT[result.value?.members.length] || '모두에게')
// 배너 그림: 이번 주 많이 고른 게임 → 지금 뜨는 게임 1위.
// 12/23: 추천 1위로 바꾸면 바로 아래 1위 큰 카드와 같은 그림이 두 번 보여서, 결과가 나와도 1위와 다른 게임을 쓴다
const { data: home } = useLive(() => '/api/v1/home')
const banner = computed(() => {
  const top = result.value?.games[0]?.app_id
  return [...(home.value?.data.picks || []), ...(home.value?.data.trending || [])].find((g) => g.app_id !== top)
})

// 넣은 스팀 주소를 닉네임으로 보여 준다. members에는 넣은 그대로 두고, 칸을 누르면 다시 주소가 보여 고칠 수 있다
const names = ref({}) // 넣은 글 → 닉네임 (못 찾으면 null, 그때는 넣은 글 그대로)
const avatars = ref({}) // 넣은 글 → 프로필 사진 (저장한 파티의 닉네임만 있으면 없음)
const problems = ref({}) // 넣은 글 → 못 찾은 이유
// 같은 사람도 주소가 여러 가지다 (/id/이름, /profiles/번호, 번호만). 스팀 번호로 비교한다. 아직 모르면 넣은 글 그대로
const steamIds = ref({}) // 넣은 글 → steamid64
const idOf = (text) => steamIds.value[text.trim()] || text.match(/(?:^|\/profiles\/)(\d{17})\/?\s*$/)?.[1] || text.trim()
const repeated = (i) => !!members.value[i].trim() && members.value.findIndex((m) => idOf(m) === idOf(members.value[i])) < i
const editing = ref(null)
const shown = (i) => (editing.value === i ? null : names.value[members.value[i].trim()])
watch([members, editing], () => members.value.forEach((m, i) => {
  const text = m.trim()
  if (!text || editing.value === i || text in names.value) return
  names.value[text] = null
  post('/api/recommend/profile/', { profile: text })
    .then((d) => { names.value[text] = d.nickname; avatars.value[text] = d.avatar; steamIds.value[text] = d.steam_id })
    .catch((e) => (problems.value[text] = e.message))
}), { deep: true, immediate: true })

// ── 12/23: '나' 칸에 넣은 스팀 프로필의 친구 목록에서 골라 넣기. 로그인하지 않아도 된다 (친구 번호는 서버에 저장하지 않음) ──
const friendsOpen = ref(false)
const friends = ref(null) // { data: [{ steam_id, name, avatar, state, game, public }], meta: { status, count } }
const friendsFor = ref('') // 이 목록을 부른 '나' 칸 글
const friendsError = ref('')
const friendQ = ref('')
const profileOf = (f) => `https://steamcommunity.com/profiles/${f.steam_id}`
const inParty = computed(() => new Set(members.value.map(idOf)))
const friendList = computed(() => {
  const q = friendQ.value.trim().toLowerCase()
  return (friends.value?.data || []).filter((f) => !q || f.name.toLowerCase().includes(q))
})
const STATE_TEXT = { in_game: '게임 중', online: '온라인', offline: '오프라인' }
const myProfile = computed(() => members.value[0]?.trim() || '')
async function loadFriends() {
  const me = myProfile.value
  if (!me || (friends.value && friendsFor.value === me)) return
  friends.value = null
  friendsError.value = ''
  friendsFor.value = me
  try {
    const d = await get(`/api/v1/account/friends?profile=${encodeURIComponent(me)}`)
    if (friendsFor.value === me) friends.value = d
  } catch (e) { if (friendsFor.value === me) friendsError.value = e.message }
}
async function toggleFriends() {
  friendsOpen.value = !friendsOpen.value
  if (friendsOpen.value) loadFriends()
}
// 목록을 연 채로 '나' 칸을 바꾸면 (칸을 벗어날 때) 새 친구 목록을 부른다
watch(editing, (i, was) => { if (was === 0 && friendsOpen.value) loadFriends() })
// 누르면 빈 친구 칸에 넣고, 없으면 칸을 더한다. 이미 넣은 친구를 다시 누르면 뺀다
function pickFriend(f) {
  if (inParty.value.has(f.steam_id)) return (members.value = members.value.filter((m, i) => i === 0 || idOf(m) !== f.steam_id))
  const text = profileOf(f)
  names.value[text] = f.name
  avatars.value[text] = f.avatar
  const empty = members.value.findIndex((m, i) => i > 0 && !m.trim())
  if (empty > 0) members.value[empty] = text
  else if (members.value.length < MAX_MEMBERS) members.value.push(text)
}

// 후보가 2.4만 개라 상위권은 %가 0.0x로 뭉개진다: 100위 안은 등수, 밖은 %
const rankLabel = (g) => (g.rank <= 100 ? `내 취향 ${g.rank}위` : `내 취향 상위 ${g.top_pct < 1 ? g.top_pct.toFixed(1) : Math.round(g.top_pct)}%`)

// "이 게임으로 할게요": 추천 결과 하나 (run_id) 에서 한 게임만 고른다. 다시 누르면 취소, 다른 게임을 누르면
// 앞 게임 취소 → 새 게임 선택 순서로 보낸다 (README 3.3 user-events). 홈 "파티픽에서 많이 고르는 게임"에 반영된다
const runId = ref('')
const chosen = ref(null)
const choosing = ref(false)
const uuid = () => crypto.randomUUID?.() ?? '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
  (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16))
const send = (type, app_id) => post('/api/v1/events', { type, run_id: runId.value, app_id })
async function choose(g) {
  if (choosing.value) return
  choosing.value = true
  try {
    if (chosen.value) await send('final_pick_cancel', chosen.value)
    if (chosen.value === g.app_id) chosen.value = null
    else {
      await send('final_pick', g.app_id)
      chosen.value = g.app_id
    }
  } catch (e) {
    error.value = e.message
  } finally {
    choosing.value = false
  }
}

// 12/22 시험: 카드에 할인과 지금 방송 값을 붙인다. 실패해도 추천은 그대로 보여 준다
const live = ref({})
async function addLive(r) {
  live.value = {}
  const games = [...(r?.games || []), ...(r?.backlog || [])]
  if (!games.length) return
  try {
    const { data } = await get(`/api/v1/games/live?ids=${games.map((g) => g.app_id).join(',')}`)
    const by = Object.fromEntries(data.map((x) => [x.app_id, x]))
    for (const g of games) for (const k of ['discount_pct', 'price_krw']) if (by[g.app_id]?.[k] != null) g[k] = by[g.app_id][k]
    live.value = by
  } catch { /* 없어도 됨 */ }
}

// 추천 이유는 결과를 먼저 보여 준 뒤 따로 받는다. 그 사이 다시 추천받으면 늦게 온 이유는 버린다
const writing = ref(false)
async function addReasons(r) {
  writing.value = !!r.reasons_id
  if (!r.reasons_id) return
  try {
    const { reasons } = await post('/api/recommend/reasons/', { id: r.reasons_id })
    for (const g of r.games) g.reason = reasons[g.app_id] || ''
  } catch { /* 이유는 덤이라 없어도 된다 */ }
  delete r.reasons_id
  if (result.value === r) writing.value = false
}
const personOf = (i) => names.value[asked.value?.members[i]] || (i < (result.value?.members.length ?? 0) ? who(i) : null)
const named = (g) => (g.reason && !solo.value ? { ...g, reason: withNames(g.reason, personOf) } : g)

// 결과가 나오면 입력 칸을 한 줄로 접는다. "조건 수정"으로 다시 편다
const folded = ref(false)
const summary = computed(() => [nameOf(asked.value?.members || []), ...filterChips(asked.value?.filters || emptyFilters())])
const crew = computed(() => (solo.value ? 1 : Math.max(result.value?.members.length || 1, asked.value?.filters.players || 0)))
function edit() {
  folded.value = false
  nextTick(() => scrollTo({ top: 0, behavior: 'smooth' }))
}

// 관심 없음: 눌러 둔 게임을 빼고 다시 추천받는다. 다시 받아도 뺀 게임은 계속 빠져 있다
const skip = ref([])
const pending = computed(() => (result.value?.games || []).filter((g) => skip.value.includes(g.app_id)).length)
const toggleSkip = (id) => (skip.value = skip.value.includes(id) ? skip.value.filter((x) => x !== id) : [...skip.value, id])

// 1위는 크게, 나머지는 고른 순서로. 등수 (#2…)는 추천 순서 그대로 둔다
const sort = ref('rank')
const SORTS = { rank: '추천순', price: '가격 낮은순', rating: '평가 높은순' }
const allTogether = ref(false) // 12/23: 함께 가진 게임을 처음엔 5개만, 누르면 다
const cards = computed(() => {
  // 12/23: 정렬하면 1위까지 같이 바꾸고, 맨 앞 게임을 큰 카드로 둔다. 순위 표시도 바뀐 순서대로 1위, 2위…
  const list = (result.value?.games || []).map((g, i) => ({ g, i }))
  const price = (g) => (g.is_free ? 0 : g.price_krw ?? Infinity)
  if (sort.value === 'price') list.sort((a, b) => (price(a.g) === price(b.g) ? a.i - b.i : price(a.g) - price(b.g)))
  if (sort.value === 'rating') list.sort((a, b) => (b.g.positive_pct ?? -1) - (a.g.positive_pct ?? -1) || a.i - b.i)
  return list
})

// 투표 시작: 지금 결과로 투표를 만들고 그 화면으로 간다. 돌아오면 보던 추천을 되살리고, 같은 결과로는 다시 만들지 않는다
const router = useRouter()
const voteError = ref('')
let voteToken = ''
watch(result, () => ([voteToken, voteError.value, allTogether.value] = ['', '', false]))
async function startVote() {
  voteError.value = ''
  try {
    // 투표는 주소만 알면 누구나 볼 수 있어서, 파티명을 직접 정하지 않았으면 닉네임 대신 인원으로 부른다
    const own = partyName.value.trim()
    const title = own && own !== nameOf(asked.value.members) ? own : `${asked.value.members.length}인 파티`
    const token = voteToken || await createVote(title, result.value.games.map((g) => g.app_id), result.value.members.map((m) => m.steam_id))
    kept.value = { result: result.value, asked: asked.value, runId: runId.value, chosen: chosen.value, opened: opened.value, token }
    defaultName(names.value[asked.value.members[0]]) // 투표 화면의 '내 이름' 기본값 = '나' 칸의 스팀 닉네임
    router.push(`/vote/${token}`)
  } catch (e) { voteError.value = e.message }
}
async function reopen() {
  const k = kept.value
  kept.value = null
  if (!k || wanted.value || route.query.tags) return
  ;[result.value, asked.value, runId.value, chosen.value, folded.value] = [k.result, k.asked, k.runId, k.chosen, true]
  if (k.opened) [opened.value, openedId.value, partyName.value, share.value] = [k.opened, k.opened.id, k.opened.name, !!k.opened.shared]
  await nextTick()
  voteToken = k.token
}

// 결과 복사: 단톡방에 붙여 넣을 글
const copied = ref('')
async function copy() {
  const lines = result.value.games.map((g, i) => `${i + 1}. ${g.name} https://store.steampowered.com/app/${g.app_id}`)
  try {
    await navigator.clipboard.writeText([`파티픽 추천 (${summary.value.slice(1).join(', ') || '조건 없음'})`, ...lines].join('\n'))
    copied.value = '✓ 복사했어요'
  } catch { copied.value = '복사하지 못했어요' }
  setTimeout(() => (copied.value = ''), 2000)
}

// 파티 저장: 지금 보이는 결과를 받을 때 쓴 파티원·조건과 함께 둔다 (그 뒤에 입력칸을 고쳐도 섞이지 않게)
const asked = ref(null) // { members: [넣은 글], filters }
const opened = ref(null) // 저장한 파티를 열어 보는 중이면 그 파티
const partyName = ref('') // 비우면 닉네임을 이어 붙인 이름
const share = ref(false) // 친구 계정에도 이 결과 보여 주기 (회원만). 저장한 파티를 보는 중이면 바로 바꾼다
const saving = ref('') // '' | 'busy' | 'done'
const saveError = ref('')
const askedMembers = computed(() => (asked.value?.members || []).map((profile) => ({ profile, nickname: names.value[profile] ?? null })))
const nameOf = (list) => list.map((m) => m.trim()).filter(Boolean).map((m, i) => names.value[m] || who(i)).join(', ').slice(0, 40)
const day = (iso) => new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })

async function save() {
  saving.value = 'busy'
  saveError.value = ''
  try {
    const p = await saveParty({ name: partyName.value.trim() || nameOf(asked.value.members), members: askedMembers.value, filters: asked.value.filters,
      result: result.value, at: new Date().toISOString(),
      shared: !!account.value && share.value })
    ;[opened.value, openedId.value, partyName.value, saving.value] = [p, p.id, p.name, 'done']
  } catch (e) {
    saveError.value = e.message
    saving.value = ''
  }
}

// 저장한 파티를 보는 중에 이름을 고치면 저장한 이름도 바꾼다
async function rename() {
  const name = partyName.value.trim() || nameOf(asked.value?.members || members.value)
  if (!opened.value || opened.value.invited || name === opened.value.name) return
  saveError.value = ''
  try {
    await changeParty(opened.value.id, { name })
    ;[opened.value, partyName.value] = [{ ...opened.value, name }, name]
  } catch (e) { saveError.value = e.message }
}

async function toggleShare() {
  if (!opened.value) return
  saveError.value = ''
  try {
    await changeParty(opened.value.id, { shared: share.value })
    opened.value = { ...opened.value, shared: share.value }
  } catch (e) {
    share.value = !share.value
    saveError.value = e.message
  }
}

const results = ref(null)
async function open(p) {
  p = JSON.parse(JSON.stringify(p)) // 새 가격을 덧붙여도 저장한 값은 그대로 둔다
  p.members.forEach((m, i) => {
    if (m.nickname) names.value[m.profile] = m.nickname
    if (p.result.members[i]?.steam_id) steamIds.value[m.profile] = p.result.members[i].steam_id
  })
  members.value = p.members.map((m) => m.profile)
  filters.value = { ...emptyFilters(), ...p.filters }
  asked.value = { members: [...members.value], filters: { ...filters.value } }
  ;[result.value, opened.value, error.value, runId.value, chosen.value] = [p.result, p, '', uuid(), null]
  ;[partyName.value, openedId.value, saving.value, saveError.value, share.value] = [p.name, p.id, '', '', !!p.shared]
  formKey.value++
  writing.value = false
  ;[folded.value, skip.value, sort.value] = [true, [], 'rank']
  addLive(result.value)
  showResults()
}
async function showResults() {
  await nextTick()
  // 12/23: 다른 화면 (저장한 결과)에서 열면 화면 이동의 '맨 위로'가 나중에 돌아서, 그 뒤에 내려간다
  await new Promise((r) => setTimeout(r, 0))
  results.value?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}

// 목록 (오른쪽 칸이나 맨 아래)에서 누른 파티를 연다. 지우면 보던 추천은 저장 안 한 상태로 돌아간다
function openWanted() {
  const p = wanted.value
  if (p) { wanted.value = null; open(p) }
}
watch(wanted, openWanted)
watch(openedId, (id) => { if (!id) opened.value = null })
onBeforeUnmount(() => (openedId.value = null))

async function submit() {
  const ids = people.value
  if (!ids.length) return (error.value = '스팀 ID나 프로필 주소를 한 명 이상 넣어 주세요')
  loading.value = true
  error.value = ''
  try {
    const used = { ...filters.value }
    result.value = await recommend(ids, used, skip.value.slice(-200))
    asked.value = { members: ids, filters: used }
    members.value = [...ids] // 빈 칸과 겹친 칸을 정리해 결과의 파티원과 순서를 맞춘다
    if (opened.value) share.value = false // 저장한 파티에서 다시 받은 새 추천은 고르기 전까지 안 보인다
    ;[openedId.value, opened.value, saving.value, saveError.value] = [null, null, '', '']
    ;[runId.value, chosen.value] = [uuid(), null]
    addLive(result.value)
    addReasons(result.value)
    folded.value = true
    showResults()
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="phero party-hero">
    <div class="phero-bg"><GameImg v-if="banner" :key="banner.app_id" :src="heroImg(banner)" :name="banner.name" :id="banner.app_id" :lazy="false" /></div>
    <div class="phero-in in">
      <p class="kick">추천</p>
      <h1>같이 할 게임,<br />혼자 할 게임.</h1>
      <p class="lede">내 스팀 계정만 넣으면 나에게 맞는 게임을,<br />친구를 더하면 모두의 취향에 맞는 게임을 골라 드려요.</p>
    </div>
  </section>

  <!-- 결과가 나오면 입력 칸을 한 줄로 접는다 -->
  <div v-if="result && folded" class="in folded">
    <p><b class="clip">{{ summary[0] }}</b><span v-for="c in summary.slice(1)" :key="c" class="tag">{{ c }}</span><span v-if="summary.length === 1" class="hint">조건 없음</span></p>
    <button class="btn ghost sm" :disabled="loading" @click="edit">조건 수정</button>
  </div>
  <div v-show="!result || !folded" class="in forge">
    <div class="forge-main">
      <section class="pbox">
        <div class="bh">
          <h3>누가 하나요?</h3>
          <small>혼자면 내 계정만, 친구를 더하면 파티 추천이에요.<template v-if="account && !account.steam_profile">
            <RouterLink class="lk" to="/account">스팀 프로필 등록</RouterLink>하면 첫 칸이 채워져요.</template></small>
        </div>
        <div ref="memberBox" class="mem">
          <div v-for="(_, i) in members" :key="i">
            <label class="mi" :class="{ me: i === 0, warn: STATUS[result?.members[i]?.status] }">
              <em>{{ who(i) }}</em>
              <img v-if="shown(i) && avatars[members[i].trim()]" class="steam-pic" :src="avatars[members[i].trim()]" alt="" />
              <input :value="shown(i) ?? members[i]" :class="{ named: shown(i) }" :title="shown(i) ? members[i] : null"
                :aria-label="`${who(i)} 스팀 ID 또는 프로필 주소`" placeholder="스팀 ID 또는 프로필 주소"
                @focus="editing = i" @blur="editing = null" @input="members[i] = $event.target.value" @keydown.enter="$event.target.blur()" />
              <small v-if="result?.members[i]?.status === 'playtime_hidden'" class="mwarn">시간 비공개</small>
              <small v-else-if="result?.members[i]?.status === 'private'" class="mwarn">비공개</small>
              <button v-if="i > 0" type="button" class="x" :aria-label="`${who(i)} 삭제`" @click="members.splice(i, 1)">✕</button>
            </label>
            <p v-if="editing !== i && problems[members[i].trim()]" class="error row-error" role="alert">{{ problems[members[i].trim()] }}</p>
            <p v-else-if="editing !== i && repeated(i)" class="error row-error" role="status">이미 넣은 사람이에요. 추천할 때는 한 번만 세요.</p>
          </div>
        </div>
        <div class="add">
          <button v-if="members.length < MAX_MEMBERS" type="button" @click="addMember">+ 친구 추가</button>
          <button type="button" :aria-expanded="friendsOpen" @click="toggleFriends">스팀 친구에서 고르기 {{ friendsOpen ? '▴' : '▾' }}</button>
          <button type="button" class="forget" title="이 브라우저에 기억해 둔 스팀 ID와 조건을 지워요" @click="forget">입력 지우기</button>
        </div>
        <div v-if="friendsOpen" class="fpick">
          <p v-if="!myProfile" class="sub">먼저 '나' 칸에 내 스팀 ID나 프로필 주소를 넣어 주세요. 로그인하지 않아도 돼요.</p>
          <p v-else-if="friendsError" class="error" role="alert">{{ friendsError }} <button type="button" @click="friendsFor = ''; loadFriends()">다시 시도</button></p>
          <p v-else-if="!friends" class="sub">스팀 친구 목록을 불러오는 중…</p>
          <p v-else-if="friends.meta.status === 'friends_private'" class="sub">스팀 친구 목록이 비공개라 볼 수 없어요. 스팀 프로필 → 개인 정보 설정에서 '친구 목록'을 공개로 바꿔 주세요.</p>
          <p v-else-if="!friends.data.length" class="sub">스팀 친구가 없어요.</p>
          <template v-else>
            <div class="fhead">
              <small>친구 {{ friends.meta.count }}명 · 누르면 친구 칸에 들어가요{{ members.length >= MAX_MEMBERS ? ' (8명이 다 찼어요)' : '' }}</small>
              <input v-if="friends.data.length > 8" v-model="friendQ" class="fsearch" placeholder="이름으로 찾기" aria-label="스팀 친구 이름으로 찾기" />
            </div>
            <ul class="flist">
              <li v-for="f in friendList" :key="f.steam_id">
                <button type="button" :aria-pressed="inParty.has(f.steam_id)" :disabled="!inParty.has(f.steam_id) && members.length >= MAX_MEMBERS && !members.some((m, i) => i > 0 && !m.trim())"
                  :title="f.public ? null : '프로필이 비공개라 이 친구의 게임 기록은 못 읽어요'" @click="pickFriend(f)">
                  <img v-if="f.avatar" :src="f.avatar" alt="" />
                  <span class="fn"><b class="clip">{{ f.name }}</b><small :class="f.state" class="clip">{{ f.state === 'in_game' && f.game ? `게임 중 · ${f.game}` : STATE_TEXT[f.state] }}</small></span>
                  <i v-if="!f.public" class="fprv">비공개</i>
                  <i v-if="inParty.has(f.steam_id)" class="fon">✓</i>
                </button>
              </li>
              <li v-if="!friendList.length" class="sub">'{{ friendQ }}' 이름의 친구가 없어요.</li>
            </ul>
          </template>
        </div>
      </section>

      <FilterForm :key="formKey" v-model="filters" />
    </div>

    <PartyHud :title="filled > 1 ? '파티 상태' : '혼자 찾기'" :filters="filters" :count="filled" :max="MAX_MEMBERS"
      @add="members.length < MAX_MEMBERS && addMember()" @fit="filters.players = filled">
      <template v-if="filled || opened" #top>
        <label class="party-name"><span>파티명</span>
          <input v-model="partyName" maxlength="40" :placeholder="nameOf(people)" :readonly="opened?.invited" @change="rename" @keydown.enter="$event.target.blur()" /></label>
      </template>
      <button class="go" :disabled="loading" @click="submit">{{ loading ? '추천 중…' : '▶ 게임 추천 받기' }}</button>
      <small v-if="loading" class="go-note">스팀 기록을 읽고 게임을 고르는 중이에요.</small>
      <p v-if="error" class="error hud-err" role="alert">{{ error }}</p>
    </PartyHud>
  </div>

  <section v-if="result" ref="results" class="sec in results">
    <div class="shead">
      <!-- 12/23: 제목 옆 화살표는 빼고, 정렬은 제목 바로 오른쪽 -->
      <div class="res-title">
        <h2>{{ solo ? '새로 해 볼 만한 게임' : '추천 결과' }}</h2>
        <div v-if="cards.length > 1" class="pills boxed sm res-sort" role="group" aria-label="정렬">
          <button v-for="(n, k) in SORTS" :key="k" :aria-pressed="sort === k" @click="sort = k">{{ n }}</button>
        </div>
      </div>
      <div v-if="result.games.length" class="res-side">
        <p class="res-btns">
          <button v-if="!solo" class="btn sm" @click="startVote">투표 시작</button>
          <button v-if="!opened" class="btn ghost sm" :disabled="saving === 'busy' || writing" @click="save">결과 저장</button>
          <button class="btn ghost sm" @click="copy">{{ copied || '결과 복사' }}</button>
        </p>
      </div>
    </div>
    <div class="res-info">
      <p v-if="opened" role="status">{{ saving === 'done' ? '✓ 저장했어요' : opened.invited ? '친구가 보여 준 결과' : '저장한 결과' }} · {{ opened.name }} · {{ day(opened.at) }}<template v-if="saving === 'done'"> · <RouterLink class="to-saved" to="/saved">저장한 결과 모아 보기 ›</RouterLink></template><template v-else>. 가격은 지금 값이에요.
        <button class="ghost" :disabled="loading" @click="submit">다시 추천받기</button></template></p>
      <!-- 12/23: 저장한 파티에만 붙는 설정이라 저장한 뒤 "저장했어요" 줄 아래에 둔다 -->
      <label v-if="opened && !opened.invited && account && result.members.length > 1" class="share">
        <input v-model="share" type="checkbox" @change="toggleShare" /> 친구 계정에도 이 결과 보여 주기
        <span class="hint">켜면 파티에 넣은 친구가 파티픽에 로그인했을 때 이 결과를 볼 수 있어요. 친구 계정에 같은 스팀 프로필이 등록돼 있어야 해요.</span></label>
      <p v-if="folded && loading" class="writing" role="status"><i aria-hidden="true" />스팀 기록을 읽고 게임을 고르는 중이에요.</p>
      <p v-else-if="writing" class="writing" role="status"><i aria-hidden="true" />AI가 추천 이유를 쓰는 중이에요. 게임은 먼저 보셔도 돼요.</p>
      <p v-for="e in [voteError, saveError, folded && error].filter(Boolean)" :key="e" class="error" role="alert">{{ e }}</p>
      <p class="mnotes">
        <template v-for="(m, i) in result.members" :key="i"><span v-if="STATUS[m.status]" class="note">{{ personOf(i) }} · {{ STATUS[m.status] }}</span></template>
        <span v-if="crewNote(asked?.filters.players, result.members.length)" class="note">{{ crewNote(asked.filters.players, result.members.length) }}</span>
      </p>
    </div>

    <aside v-if="result.taste && result.games.length" class="taste">   <!-- 12/23: 1위와 2위 사이에서 결과 제목 아래로 옮김 -->
      <h4>{{ solo ? '내 취향 요약' : '파티 취향 요약' }}</h4>
      <div>
        <template v-if="result.taste.tags.length">
          <small>{{ solo ? '많이 즐긴 장르' : '모두 즐기는 장르' }}</small>
          <p class="tags"><span v-for="t in result.taste.tags" :key="t" class="chip">{{ t }}</span></p>
        </template>
        <p v-else class="hint">{{ result.members.every((m) => m.status === 'private') ? '플레이 기록이 공개되면 취향을 보여 드려요.' : '겹치는 장르를 찾지 못했어요.' }}</p>
      </div>
      <div v-if="!solo">
        <small>함께 가진 게임 {{ result.taste.together_count }}개</small>
        <p v-if="result.taste.together.length" class="tags"><RouterLink v-for="t in allTogether ? result.taste.together : result.taste.together.slice(0, 5)" :key="t.app_id" class="chip" :to="`/games/${t.app_id}`">{{ t.name }}</RouterLink>
          <button v-if="result.taste.together.length > 5" type="button" class="chip more" :aria-expanded="allTogether" @click="allTogether = !allTogether">{{ allTogether ? '접기' : `+${result.taste.together.length - 5}개 더 보기` }}</button></p>
      </div>
    </aside>

    <div v-if="!result.games.length" class="status-box">
      <p>조건에 맞는 게임이 없어요. {{ result.blockers?.length ? '이 조건 하나만 빼면 찾을 수 있어요.' : '여러 조건이 겹쳐서 그래요. 조건을 두 개 이상 풀어 보세요.' }}</p>
      <p v-for="b in result.blockers || []" :key="b.condition"><b>{{ b.condition }}</b>{{ b.count ? ` 빼면 ${b.count.toLocaleString()}개` : '' }}</p>
    </div>
    <!-- 12/23: 1위와 2위 사이에 있어 목록이 잘린 것 같아 1위 위로 옮김 -->
    <div v-if="result.games.length && skip.length" class="rest-bar">
      <p v-if="skip.length">
        <button v-if="pending" class="btn sm" :disabled="loading" @click="submit">{{ pending }}개 빼고 다시 추천</button>
        <button class="ghost" @click="skip = []">뺀 게임 {{ skip.length }}개 모두 되돌리기</button>
      </p>
    </div>
    <ol v-if="result.games.length" class="rcards">
      <template v-for="({ g, i }, at) in cards" :key="`${g.app_id}-${at === 0}`">
        <GameCard :game="named(g)" :live="live[g.app_id]" :crew="crew" :feature="at === 0" :class="{ chosen: chosen === g.app_id, skipped: skip.includes(g.app_id) }">
          <template #badge>{{ sort !== 'rank' ? `${at + 1}위` : solo ? rankLabel(g) : `#${at + 1}` }}</template>
          <template #action>
            <button class="pick" :class="{ on: chosen === g.app_id }" :aria-pressed="chosen === g.app_id" :disabled="choosing" @click="choose(g)">
              {{ chosen === g.app_id ? '✓ 이 게임으로 정했어요' : '이 게임으로 할게요' }}
            </button>
            <button class="ghost" :aria-pressed="skip.includes(g.app_id)" @click="toggleSkip(g.app_id)">{{ skip.includes(g.app_id) ? '빼기 취소' : '관심 없음' }}</button>
          </template>
        </GameCard>
      </template>
    </ol>
    <p v-if="result.games.length" class="how" role="status">{{ chosen ? '골랐어요! 다시 누르면 취소돼요. 고른 게임은 홈의 "가장 많이 고른 게임"에 모여요.' : '할 게임을 정하면 "이 게임으로 할게요"를 눌러 주세요. 고른 게임은 홈의 "가장 많이 고른 게임"에 모여요.' }}</p>
  </section>

  <section v-if="solo && result.backlog?.length" class="sec in">
    <div class="shead">
      <div><p class="k2">다른 보유자보다 적게 플레이한 게임 중 취향에 가까운 순서예요</p><h2>사 두고 덜 해 본 게임</h2></div>
    </div>
    <ol class="rcards plain">
      <GameCard v-for="g in result.backlog" :key="g.app_id" :game="g" :live="live[g.app_id]" />
    </ol>
  </section>

</template>

<style>
.party-hero { height: 400px; }
.res-info .to-saved { color: var(--violet-ink); font-weight: 500; }
.res-info .to-saved:hover { text-decoration: underline; text-underline-offset: 3px; }
.party-hero .phero-bg { left: auto; width: 80%; right: -120px; }
.party-hero::after { background: linear-gradient(90deg, var(--bg) 30%, rgb(var(--bg-rgb) / .8) 46%, transparent 72%), linear-gradient(0deg, var(--bg) 4%, transparent 44%), linear-gradient(180deg, rgb(var(--bg-rgb) / .8), transparent 26%); }
.party-hero .phero-in { padding-top: 122px; }
.party-hero h1 { font-size: 48px; line-height: 1.25; }

.forge { display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 20px; margin-top: -20px; position: relative; z-index: 3; align-items: stretch; }
.forge-main { display: flex; flex-direction: column; gap: 20px; min-width: 0; }
.pbox { background: var(--panel); border-radius: 18px; padding: 26px 28px; display: flex; flex-direction: column; }
.bh { display: flex; justify-content: space-between; align-items: baseline; gap: 6px 16px; flex-wrap: wrap; margin-bottom: 18px; }
.bh h3 { font: 700 21px/1.3 var(--font); }
.bh small { font-size: 13.5px; }
.lk { color: var(--violet3); font-weight: 500; text-decoration: underline; text-underline-offset: 3px; }
.mem { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.mi { display: flex; align-items: center; gap: 12px; background: var(--panel2); border-radius: 12px; height: 54px; padding: 0 12px 0 16px; border: 1px solid transparent; min-width: 0; }
.mi:focus-within { border-color: var(--violet2); }
.mi em { flex: none; font-style: normal; font-weight: 500; font-size: 13px; background: var(--line2); border-radius: 20px; padding: 3px 11px; }
.mi.me em { background: var(--violet); color: #fff; }
.mi input { flex: 1; min-width: 0; border: 0; outline: none; background: none; font-size: 15px; }
.mi input::placeholder { color: var(--faint); }
.mi.warn { border-color: #F0B04F80; }
.mwarn { color: var(--gold); font-size: 12.5px; white-space: nowrap; }
.mi .x { border: 0; background: none; color: var(--muted); padding: 4px; }
.mi .x:hover { color: var(--ink); }
.add { display: flex; gap: 22px; margin-top: 14px; }
.add button { border: 0; background: none; padding: 0; font-weight: 500; color: var(--violet3); }
.add .forget { margin-left: auto; color: var(--muted); font-weight: 300; }
.add button:hover { text-decoration: underline; text-underline-offset: 3px; }
/* 12/23 스팀 친구에서 고르기 */
.fpick { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
.fhead { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 10px; }
.fsearch { width: 200px; background: var(--panel2); border: 1px solid transparent; border-radius: 10px; padding: 7px 12px; font-size: 14px; outline: none; }
.fsearch:focus { border-color: var(--violet2); }
.flist { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 210px), 1fr)); gap: 8px; max-height: 236px; overflow-y: auto; scrollbar-width: thin; }
.flist button { position: relative; width: 100%; display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 12px; border: 1px solid transparent; background: var(--panel2); text-align: left; }
.flist button:hover:not(:disabled) { border-color: var(--line2); }
.flist button[aria-pressed='true'] { border-color: var(--violet2); background: rgb(154 85 255 / .12); }
.flist button:disabled { opacity: .45; cursor: default; }
.flist img { flex: none; width: 36px; height: 36px; border-radius: 8px; }
.fn { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.fn b { font-weight: 500; font-size: 14.5px; }
.fn small { font-size: 12px; }
.fn small.in_game { color: var(--green-ink); }
.fn small.online { color: var(--sky); }
.fprv { flex: none; font-style: normal; font-size: 11.5px; color: var(--muted); border: 1px solid var(--line2); border-radius: 6px; padding: 1px 6px; }
.fon { flex: none; font-style: normal; font-weight: 700; color: var(--violet3); }

.ask { display: flex; gap: 10px; }
.ask .field-in { flex: 1; background: var(--panel2); border-color: transparent; }
.cond { margin-top: 22px; padding-top: 18px; border-top: 1px solid var(--line); }
.cond > summary { display: flex; justify-content: space-between; align-items: center; cursor: pointer; list-style: none; font-weight: 500; }
.cond > summary::-webkit-details-marker { display: none; }
.cond > summary small { color: var(--violet3); font-size: 14px; }
.cond[open] > summary { margin-bottom: 14px; }
.fg { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }
.fg > * { background: var(--panel2); border-radius: 12px; padding: 10px 16px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.fg select { background: none; border: 0; padding: 0; font-weight: 500; font-size: 16px; }
.fg b { font-weight: 500; font-size: 16px; }
.fg .check { display: flex; flex-direction: row; align-items: center; gap: 8px; font-weight: 500; }
.tag-pick { display: flex; flex-wrap: wrap; gap: 8px; }
.tc { border: 0; font-size: 14px; padding: 6px 15px; border-radius: 30px; background: var(--panel2); color: var(--soft); }
.tc:hover { box-shadow: inset 0 0 0 1px var(--line2); }
.tc.inc { background: var(--violet); color: #fff; font-weight: 500; }
.tc.exc { background: #FF274733; color: #FF8A9B; font-weight: 500; box-shadow: inset 0 0 0 1px #FF274780; }
:root[data-theme='light'] .tc.exc { color: #D0153A; }
.cond .hint { margin-top: 12px; }

.hud { background: linear-gradient(170deg, #5A14AE, #3C0B7D); color: #fff; border-radius: 18px; padding: 26px 26px 24px; display: flex; flex-direction: column; }
.hud h3 { font: 700 21px/1.3 var(--font); }
.hud .mr { display: flex; justify-content: space-between; margin-top: 22px; font-size: 15px; }
.hud .mr b { font: 700 20px/1 var(--font); }
.hud .meter { display: flex; gap: 5px; margin-top: 10px; }
.hud .meter i { flex: 1; height: 12px; border-radius: 3px; background: #ffffff26; }
.hud .meter i.on { background: #fff; }
.hc { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 28px; }
.hc span { font-size: 13.5px; padding: 4px 12px; border-radius: 20px; background: #ffffff26; }
.hud small { color: #DCCAF4; }
.go { margin-top: auto; border: 0; background: #fff; color: #43058A; border-radius: 40px; padding: 16px; font: 700 18px/1 var(--font); }
.go:hover { filter: brightness(.96); }
.go:disabled { opacity: .75; cursor: progress; }
.go-note { text-align: center; margin-top: 10px; }
.hud-err { margin-top: 10px; color: #FFB3C0; text-align: center; }

.results .shead { margin-bottom: 28px; }
.results .shead h2 { font-size: 30px; }
.mnotes { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
.note { font-size: 14px; color: var(--gold); background: #F0B04F1a; border-radius: 30px; padding: 6px 16px; }
.rcards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 22px; }
.rcard { position: relative; min-height: 520px; display: flex; flex-direction: column; justify-content: flex-end; border-radius: 18px; overflow: hidden; background: var(--panel); }   /* 12/23: 높이 고정 → 최소 높이 (추천 이유가 … 으로 잘리던 것) */
.rcard.feat { grid-column: 1 / -1; min-height: 500px; border-radius: 22px; margin-bottom: 2px; }
.rc-img { position: absolute; inset: 0; }
.rc-img img, .rc-img .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: 50% 0%; aspect-ratio: auto; }
.rcard.feat .rc-img img { object-position: 50% 30%; }
.rcard::after { content: ''; position: absolute; inset: 0; pointer-events: none;
  background: linear-gradient(0deg, var(--bg) 6%, rgb(var(--bg-rgb) / .94) 36%, rgb(var(--bg-rgb) / .44) 56%, transparent 72%); }
.rcard.feat::after { background: linear-gradient(90deg, rgb(var(--bg-rgb) / .95) 0%, rgb(var(--bg-rgb) / .8) 34%, transparent 66%), linear-gradient(0deg, rgb(var(--bg-rgb) / .8), transparent 40%); }
.rcard.chosen { box-shadow: 0 0 0 3px var(--violet2); }
.tp { position: absolute; z-index: 2; left: 18px; right: 18px; top: 18px; display: flex; justify-content: space-between; align-items: center; pointer-events: none; }
.tp em { font-style: normal; background: var(--violet); color: #fff; font: 700 15px/1 var(--font); padding: 8px 13px; border-radius: 30px; }
.tp em:empty { display: none; }
.tp .off { background: var(--red); color: #fff; font: 500 17px/1.3 var(--font); padding: 3px 10px; border-radius: 7px; text-decoration: none; margin-left: auto; }
.feat .tp { left: 30px; right: 30px; top: 28px; }
.feat .tp em { font-size: 19px; padding: 9px 16px; }
.feat .tp .off { font-size: 20px; }
.ov { position: absolute; z-index: 2; left: 22px; right: 22px; bottom: 22px; }
.rcard .ov { position: relative; left: auto; right: auto; bottom: auto; margin: 0 22px 22px; padding-top: 72px; }   /* 12/23: 결과 카드만 글 길이만큼 늘어나게 */
.rcard.feat .ov { margin: 0 0 42px 44px; width: min(560px, 100% - 88px); }
.ov .lab { color: var(--violet-ink); font-weight: 500; }
.nm { font: 700 24px/1.25 var(--font); }
.nm a:hover { text-decoration: underline; text-underline-offset: 4px; }
.feat .nm { font-size: 46px; line-height: 1.2; margin: 6px 0 12px; letter-spacing: -.02em; }
.ov .key { display: flex; gap: 4px 10px; align-items: center; flex-wrap: wrap; color: var(--soft); font-size: 13.5px; margin: 6px 0 10px; }
.feat .ov .key { font-size: 16px; }
.ov .key b { color: var(--ink); font-weight: 500; }
.ov .key .tail { display: inline-flex; gap: 10px; white-space: nowrap; }
.lvt { color: #FF8A9B; }
:root[data-theme='light'] .lvt { color: #D0153A; }
.tg { display: flex; gap: 6px; flex-wrap: wrap; }
.tg i { font-style: normal; font-size: 12.5px; background: var(--chip); backdrop-filter: blur(4px); border-radius: 20px; padding: 2px 11px; color: var(--soft); }
.feat .tg { margin: 14px 0 16px; }
.ov .why { font-size: 14px; line-height: 1.6; color: var(--soft); margin: 12px 0 16px; }
.feat .ov .why { font-size: 17px; line-height: 1.7; border-left: 3px solid var(--violet2); padding-left: 16px; }
.rc-act { display: flex; flex-wrap: wrap; gap: 10px; }
.rcard .rc-act { margin-top: 14px; }   /* 12/23: 추천 이유를 쓰는 동안 (이유 없음) 태그와 버튼이 붙던 것 */
.pick { flex: 1; border: 0; text-align: center; border-radius: 30px; padding: 10px; font-weight: 500; font-size: 14.5px; background: var(--chip); color: var(--ink); backdrop-filter: blur(4px); }
.pick:hover { box-shadow: inset 0 0 0 1px var(--line2); }
.pick.on { background: var(--violet); color: #fff; }
.feat .pick { flex: none; padding: 13px 28px; font-size: 16px; background: var(--violet); color: #fff; }
.feat .pick.on { background: #5A14AE; }
.how { text-align: center; color: var(--muted); margin-top: 34px; font-size: 14px; }

/* 12/23: 닉네임·파티 저장·투표·취향 요약·관심 없음 */
.mi .steam-pic { flex: none; width: 30px; height: 30px; border-radius: 6px; }
.mi input.named { font-weight: 500; }
.row-error { margin-top: 6px; padding-left: 16px; font-size: 13px; }
.folded { margin-top: -20px; position: relative; z-index: 3; scroll-margin-top: 16px; display: flex; align-items: center; justify-content: space-between; gap: 16px; background: var(--panel); border-radius: 18px; padding: 16px 20px 16px 28px; }
.folded p { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
.folded b { font-size: 17px; font-weight: 500; max-width: 100%; margin-right: 6px; }
.folded .btn { flex: none; }
.folded + .forge + .results { padding-top: 48px; }
.party-name { display: flex; align-items: center; gap: 12px; margin-top: 16px; font-size: 15px; white-space: nowrap; }
.party-name input { flex: 1; min-width: 0; border: 0; border-radius: 12px; background: #ffffff26; padding: 9px 14px; font-weight: 500; }
.party-name input::placeholder { color: #DCCAF4; font-weight: 300; }
.party-name input:read-only { opacity: .7; }
.hud .crew { margin-top: 14px; border-radius: 12px; background: #ffffff1f; padding: 10px 14px; font-size: 13.5px; }
.hud .crew button { border: 0; background: none; padding: 4px 12px 0 0; font-weight: 500; text-decoration: underline; text-underline-offset: 3px; }
.res-side { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; max-width: 460px; }
.res-btns { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.res-title { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 22px; }
.results .shead { align-items: center; }
.res-side { flex-direction: row; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 10px 16px; max-width: none; }
.taste .chip.more { border: 0; margin: 0; cursor: pointer; color: var(--violet-ink); }   /* 다른 규칙의 위 여백 24px이 붙어 줄 간격이 벌어졌음 */
.taste .tags { align-items: center; align-content: flex-start; }
.taste { margin-bottom: 22px; }
.results .shead { margin-bottom: 14px; }
.res-info { display: grid; gap: 10px; margin-bottom: 22px; font-size: 14px; color: var(--soft); }
.res-info .mnotes { justify-content: flex-start; }
.res-info .mnotes:empty { display: none; }
.share { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
.writing { display: flex; align-items: center; gap: 9px; }
.writing i { width: 8px; height: 8px; border-radius: 50%; background: var(--violet2); animation: blink 1.2s ease-in-out infinite; }
@keyframes blink { 50% { opacity: .25; } }
.under-top { grid-column: 1 / -1; display: grid; gap: 18px; }
.taste { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px 40px; background: var(--panel); border-radius: 18px; padding: 22px 28px; }
.taste h4 { grid-column: 1 / -1; margin: 0 0 -8px; font: 700 18px/1.35 var(--font); }
.taste small { display: block; }
.taste > div:only-of-type { grid-column: 1 / -1; }   /* 12/23: 반반으로 나누고, 혼자일 때는 한 칸 전체 */
.taste .tags { margin-top: 8px; }
.taste .chip { font-size: 13.5px; padding: 4px 13px; }
.taste a.chip:hover { color: var(--violet3); }
.taste .hint { margin-top: 0; }
.rest-bar { margin-bottom: 18px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
.rest-bar > p { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-left: auto; }
.rcard .key a { color: var(--violet-ink); font-weight: 500; }
.rcard .key a:hover { text-decoration: underline; text-underline-offset: 3px; }
.rcard.skipped { opacity: .45; }
.ask-notes { margin-top: 14px; display: grid; gap: 6px; border-radius: 12px; background: var(--panel2); padding: 12px 16px; font-size: 13.5px; color: var(--soft); }
.tag-find { margin-top: 12px; max-width: 320px; min-height: 44px; }

@media (max-width: 1000px) {
  .forge { grid-template-columns: minmax(0, 1fr); }
  .rcards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .mem, .fg { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 720px) {
  .taste { grid-template-columns: minmax(0, 1fr); }
  .res-side { justify-content: flex-start; }
  .res-btns { justify-content: flex-start; }
  .party-hero .phero-bg { width: 100%; right: 0; }
  .party-hero h1 { font-size: 34px; }
  .rcards { grid-template-columns: minmax(0, 1fr); }
  .rcard.feat { min-height: 600px; }
  .feat .nm { font-size: 32px; }
  .rcard.feat .ov { margin: 0 22px 22px; width: auto; }
  .ask { flex-direction: column; }
}
</style>
