<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { account, loadAccount } from '../account'
import { crewNote, emptyFilters, filterChips, get, post, recommend, STATUS } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import PageHead from '../components/PageHead.vue'
import PartyHud from '../components/PartyHud.vue'
import { withNames } from '../names'
import { useRoute, useRouter } from 'vue-router'
import { createVote, kept } from '../votes'
import MyParties from '../components/MyParties.vue'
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
// 오른쪽 칸 높이를 '혼자·조건 없음' 화면으로 잰 다음에 채운다 (아래 onMounted)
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

// 오른쪽 '혼자 찾기' 칸은 기본 화면 (혼자, 조건 없음·접힘)의 왼쪽 높이에 맞춰 둔다.
// 기억해 둔 친구·조건은 잰 뒤에 채우고, 왼쪽이 늘어나도 따라 늘지 않는다. 두 칸이 위아래로 쌓이는 좁은 화면에서는 높이를 정하지 않는다
const left = ref(null)
const hudHeight = ref(null)
const WIDE = '(min-width: 861px)'
async function measure() {
  if (!matchMedia(WIDE).matches) return (hudHeight.value = null)
  if (hudHeight.value != null) return
  await document.fonts?.ready
  await nextTick()
  if (left.value) hudHeight.value = left.value.offsetHeight
}
const wide = matchMedia(WIDE)
onMounted(async () => { if (account.value) refreshParties(); await measure(); restore(); if (starter.value) [members.value[0], starter.value] = [starter.value, '']; fromGame(); reopen(); openWanted(); wide.addEventListener('change', measure) })
onBeforeUnmount(() => wide.removeEventListener('change', measure))
const result = ref(null)
const loading = ref(false)
const error = ref('')

const filled = computed(() => members.value.filter((m) => m.trim()).length)
const solo = computed(() => result.value?.members.length === 1)
const who = (i) => (i === 0 ? '나' : `친구 ${i}`)

// 넣은 스팀 주소를 닉네임으로 보여 준다. members에는 넣은 그대로 두고, 칸을 누르면 다시 주소가 보여 고칠 수 있다
const names = ref({}) // 넣은 글 → 닉네임 (못 찾으면 null, 그때는 넣은 글 그대로)
const avatars = ref({}) // 넣은 글 → 프로필 사진 (저장한 파티의 닉네임만 있으면 없음)
const problems = ref({}) // 넣은 글 → 못 찾은 이유
const editing = ref(null)
const shown = (i) => (editing.value === i ? null : names.value[members.value[i].trim()])
watch([members, editing], () => members.value.forEach((m, i) => {
  const text = m.trim()
  if (!text || editing.value === i || text in names.value) return
  names.value[text] = null
  post('/api/recommend/profile/', { profile: text })
    .then((d) => { names.value[text] = d.nickname; avatars.value[text] = d.avatar })
    .catch((e) => (problems.value[text] = e.message))
}), { deep: true, immediate: true })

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

// 1순위는 크게, 나머지는 고른 순서로. 등수 (#2…)는 추천 순서 그대로 둔다
const sort = ref('rank')
const SORTS = { rank: '추천순', price: '가격 낮은순', rating: '평가 높은순' }
const rest = computed(() => {
  const list = (result.value?.games || []).map((g, i) => ({ g, i })).slice(1)
  const price = (g) => (g.is_free ? 0 : g.price_krw ?? Infinity)
  if (sort.value === 'price') list.sort((a, b) => (price(a.g) === price(b.g) ? a.i - b.i : price(a.g) - price(b.g)))
  if (sort.value === 'rating') list.sort((a, b) => (b.g.positive_pct ?? -1) - (a.g.positive_pct ?? -1) || a.i - b.i)
  return list
})

// 투표 시작: 지금 결과로 투표를 만들고 그 화면으로 간다. 돌아오면 보던 추천을 되살리고, 같은 결과로는 다시 만들지 않는다
const router = useRouter()
const voteError = ref('')
let voteToken = ''
watch(result, () => ([voteToken, voteError.value] = ['', '']))
async function startVote() {
  voteError.value = ''
  try {
    const title = partyName.value.trim() || nameOf(asked.value.members)
    const token = voteToken || await createVote(title, result.value.games.map((g) => g.app_id), result.value.members.map((m) => m.steam_id))
    kept.value = { result: result.value, asked: asked.value, runId: runId.value, chosen: chosen.value, opened: opened.value, token }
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
const share = ref(false) // 파티원에게도 보이기 (회원만). 저장한 파티를 보는 중이면 바로 바꾼다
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
  for (const m of p.members) if (m.nickname) names.value[m.profile] = m.nickname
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
  const ids = members.value.map((m) => m.trim()).filter(Boolean)
  if (!ids.length) return (error.value = '스팀 ID나 프로필 주소를 한 명 이상 넣어 주세요')
  loading.value = true
  error.value = ''
  try {
    const used = { ...filters.value }
    result.value = await recommend(ids, used, skip.value.slice(-200))
    asked.value = { members: ids, filters: used }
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
  <PageHead label="추천" title="누구랑 할까요?">
    내 스팀 계정만 넣으면 나에게 맞는 게임을, 친구를 더하면 모두의 취향에 맞는 게임을 골라 드려요.
  </PageHead>

  <div v-if="result && folded" ref="results" class="folded">
    <p><b class="clip">{{ summary[0] }}</b><span v-for="c in summary.slice(1)" :key="c" class="tag">{{ c }}</span><span v-if="summary.length === 1" class="hint">조건 없음</span></p>
    <button :disabled="loading" @click="edit">조건 수정</button>
  </div>
  <div v-show="!result || !folded" class="forge">
  <div ref="left" class="forge-main">
  <section>
    <!-- 안내는 제목 오른쪽 한 줄 (칸이 길어지지 않게) -->
    <div class="cond-head">
      <h3>누가 하나요?</h3>
      <span class="hint">혼자면 내 계정만, 친구를 더하면 파티 추천이에요. <template v-if="account && !account.steam_profile">
        <RouterLink to="/account">스팀 프로필 등록</RouterLink>하면 첫 칸이 채워져요.</template><template v-else-if="account === null">
        <RouterLink to="/login">로그인</RouterLink>하면 첫 칸이 채워져요.</template></span>
    </div>
    <template v-for="(_, i) in members" :key="i">
    <div class="row">
      <img v-if="shown(i) && avatars[members[i].trim()]" class="steam-pic" :src="avatars[members[i].trim()]" alt="" />
      <input :value="shown(i) ?? members[i]" :class="{ named: shown(i) }" :title="shown(i) ? members[i] : null"
        :aria-label="`${who(i)}: 스팀 ID 또는 프로필 주소`" :placeholder="`${who(i)}: 스팀 ID 또는 프로필 주소`"
        @focus="editing = i" @blur="editing = null" @input="members[i] = $event.target.value" @keydown.enter="$event.target.blur()" />
      <button v-if="i > 0" class="ghost" @click="members.splice(i, 1)" :aria-label="`${who(i)} 삭제`">✕</button>
    </div>
    <p v-if="editing !== i && problems[members[i].trim()]" class="error row-error" role="alert">{{ problems[members[i].trim()] }}</p>
    </template>
    <div class="row add-row">
      <button v-if="members.length < MAX_MEMBERS" class="ghost add" @click="members.push('')">+ 친구 추가</button>
      <button class="ghost add forget" type="button" title="이 브라우저에 기억해 둔 스팀 ID와 조건을 지워요" @click="forget">입력 지우기</button>
    </div>
  </section>

  <FilterForm :key="formKey" v-model="filters" />
  </div>

  <PartyHud :style="hudHeight ? { minHeight: `${hudHeight}px` } : null" :title="filled > 1 ? '파티 상태' : '혼자 찾기'" :filters="filters" :count="filled" :max="MAX_MEMBERS"
    @add="members.length < MAX_MEMBERS && members.push('')" @fit="filters.players = filled">
    <template v-if="filled || opened" #top>
      <label class="party-name"><span>파티명</span>
        <input v-model="partyName" maxlength="40" :placeholder="nameOf(members)" :readonly="opened?.invited" @change="rename" @keydown.enter="$event.target.blur()" /></label>
    </template>
    <button class="primary" :disabled="loading" @click="submit">
      {{ loading ? '스팀 기록 읽고 게임 고르는 중…' : '게임 추천 받기' }}
    </button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </PartyHud>
  </div>

  <!-- 결과가 나오기 전 아래 칸: 쓰는 순서 세 단계 (12/22) -->
  <ol v-if="!result && !loading" class="how3" aria-label="추천 받는 순서">
    <li><p class="how3-t"><span class="step">1</span><b>누가 할지 넣어요</b></p><small>내 스팀 ID를 넣고, 친구와 하면 "+ 친구 추가"로 최대 8명까지 더해요. 프로필이 공개여야 기록을 읽을 수 있어요.</small></li>
    <li><p class="how3-t"><span class="step">2</span><b>조건을 넣어요</b></p><small>말로 쓰고 "조건으로 바꾸기"를 누르거나 "세부 조건"에서 직접 골라요. 비워 두면 전체에서 골라요.</small></li>
    <li><p class="how3-t"><span class="step">3</span><b>추천 받기를 눌러요</b></p><small>플레이 기록으로 모두에게 맞는 게임을 고르고, AI가 추천 이유를 써 줘요.</small></li>
  </ol>

  <template v-if="result">
    <section class="results">
      <div class="cond-head">
        <h3>{{ solo ? '새로 해 볼 만한 게임' : '추천 결과' }}</h3>
        <span v-if="opened" class="hint" role="status">{{ saving === 'done' ? '✓ 저장했어요' : opened.invited ? '초대받은 파티' : '저장한 파티' }} · {{ opened.name }} · {{ day(opened.at) }}<template v-if="saving !== 'done'">. 가격은 지금 값이에요.
          <button class="ghost" :disabled="loading" @click="submit">다시 추천받기</button></template></span>
        <span class="res-btns">
          <button v-if="result.games.length" class="ghost" @click="copy">{{ copied || '결과 복사' }}</button>
          <button v-if="result.games.length && !solo" class="search sm" @click="startVote">투표 시작</button>
          <button v-if="!opened && result.games.length" :disabled="saving === 'busy' || writing" @click="save">파티 저장</button>
        </span>
      </div>
      <p v-if="voteError" class="error" role="alert">{{ voteError }}</p>
      <p v-if="folded && loading" class="hint writing" role="status"><i aria-hidden="true" />스팀 기록 읽고 게임 고르는 중이에요.</p>
      <p v-if="folded && error" class="error" role="alert">{{ error }}</p>
      <label v-if="account && result.members.length > 1 && !opened?.invited" class="check share">
        <input v-model="share" type="checkbox" @change="toggleShare" /> 파티원에게도 보이기
        <span class="hint">같은 스팀 프로필을 등록한 친구의 "초대받은 파티"에 떠요. 파티명, 파티원, 추천 게임이 보여요.</span></label>
      <p v-if="saveError" class="error" role="alert">{{ saveError }}</p>
      <ul class="notes">
        <template v-for="(m, i) in result.members" :key="i">
          <li v-if="STATUS[m.status]">{{ personOf(i) }} · {{ STATUS[m.status] }}</li>
        </template>
        <li v-if="crewNote(asked?.filters.players, result.members.length)">{{ crewNote(asked.filters.players, result.members.length) }}</li>
      </ul>
      <div v-if="!result.games.length" class="sub">
        <p>조건에 맞는 게임이 없어요. {{ result.blockers?.length ? '이 조건 하나만 빼면 찾을 수 있어요.' : '여러 조건이 겹쳐서 그래요. 조건을 두 개 이상 풀어 보세요.' }}</p>
        <ul v-if="result.blockers?.length">
          <li v-for="b in result.blockers" :key="b.condition"><b>{{ b.condition }}</b>{{ b.count ? ` 빼면 ${b.count.toLocaleString()}개` : '' }}</li>
        </ul>
      </div>
      <p v-else class="hint" role="status">{{ chosen ? '골랐어요! 다시 누르면 취소돼요. 고른 게임은 홈의 "파티픽에서 많이 고르는 게임"에 모여요.' : '할 게임을 정하면 "이 게임으로 할게요"를 눌러 주세요.' }}</p>
      <p v-if="writing" class="hint writing" role="status"><i aria-hidden="true" />AI가 추천 이유를 쓰는 중이에요. 게임은 먼저 보셔도 돼요.</p>
      <div v-if="result.games.length" class="top-pick">
        <ol class="cards one">
        <GameCard v-for="g in result.games.slice(0, 1)" :key="g.app_id" :game="named(g)" :live="live[g.app_id]" :crew="crew" :class="{ chosen: chosen === g.app_id, skipped: skip.includes(g.app_id) }">
          <template #badge>{{ solo ? rankLabel(g) : '1순위' }}</template>
          <template #action>
            <div class="card-btns">
              <button class="pick" :class="{ on: chosen === g.app_id }" :aria-pressed="chosen === g.app_id" :disabled="choosing" @click="choose(g)">
                {{ chosen === g.app_id ? '✓ 이 게임으로 정했어요' : '이 게임으로 할게요' }}
              </button>
              <button class="ghost" :aria-pressed="skip.includes(g.app_id)" @click="toggleSkip(g.app_id)">{{ skip.includes(g.app_id) ? '빼기 취소' : '관심 없음' }}</button>
            </div>
          </template>
        </GameCard>
        </ol>
        <aside v-if="result.taste" class="taste">
          <h4>{{ solo ? '내 취향 요약' : '파티 취향 요약' }}</h4>
          <template v-if="result.taste.tags.length">
            <small>{{ solo ? '많이 즐긴 장르' : '모두 즐기는 장르' }}</small>
            <p class="tags"><span v-for="t in result.taste.tags" :key="t" class="tag">{{ t }}</span></p>
          </template>
          <p v-else class="hint">{{ result.members.every((m) => m.status === 'private') ? '플레이 기록이 공개되면 취향을 보여 드려요.' : '겹치는 장르를 찾지 못했어요.' }}</p>
          <template v-if="!solo">
            <small>함께 가진 게임 {{ result.taste.together_count }}개</small>
            <ul v-if="result.taste.together.length">
              <li v-for="t in result.taste.together" :key="t.app_id"><RouterLink class="clip" :to="`/games/${t.app_id}`">{{ t.name }}</RouterLink></li>
            </ul>
            <p class="hint">추천은 파티원 누구도 없는 게임에서만 골라요. 총비용은 {{ crew }}명이 모두 살 때예요.</p>
          </template>
        </aside>
      </div>
      <div v-if="rest.length || skip.length" class="rest-bar">
        <label v-if="rest.length">정렬 <select v-model="sort"><option v-for="(n, k) in SORTS" :key="k" :value="k">{{ n }}</option></select></label>
        <span v-if="skip.length">
          <button v-if="pending" class="search sm" :disabled="loading" @click="submit">{{ pending }}개 빼고 다시 추천</button>
          <button class="ghost" @click="skip = []">뺀 게임 {{ skip.length }}개 모두 되돌리기</button>
        </span>
      </div>
      <ol class="cards">
        <GameCard v-for="{ g, i } in rest" v-tilt :key="g.app_id" :game="named(g)" :live="live[g.app_id]" :crew="crew" :class="{ chosen: chosen === g.app_id, skipped: skip.includes(g.app_id) }">
          <template #badge>{{ solo ? rankLabel(g) : `#${i + 1}` }}</template>
          <template #action>
            <div class="card-btns">
              <button class="pick" :class="{ on: chosen === g.app_id }" :aria-pressed="chosen === g.app_id" :disabled="choosing" @click="choose(g)">
                {{ chosen === g.app_id ? '✓ 이 게임으로 정했어요' : '이 게임으로 할게요' }}
              </button>
              <button class="ghost" :aria-pressed="skip.includes(g.app_id)" @click="toggleSkip(g.app_id)">{{ skip.includes(g.app_id) ? '빼기 취소' : '관심 없음' }}</button>
            </div>
          </template>
        </GameCard>
      </ol>
    </section>

    <section v-if="solo && result.backlog?.length">
      <h3>사 두고 덜 해 본 게임</h3>
      <p class="sub">다른 보유자보다 적게 플레이한 게임 중 취향에 가까운 순서예요.</p>
      <ol class="cards">
        <GameCard v-for="g in result.backlog" v-tilt :key="g.app_id" :game="g" :live="live[g.app_id]" />
      </ol>
    </section>
  </template>

  <!-- 오른쪽 칸이 없는 좁은 화면에서만 (넓으면 RecentSide 맨 위) -->
  <MyParties class="below" />
</template>
