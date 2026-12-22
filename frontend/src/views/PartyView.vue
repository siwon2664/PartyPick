<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { account, loadAccount } from '../account'
import { emptyFilters, get, heroImg, post, recommend, STATUS, useLive } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import GameImg from '../components/GameImg.vue'
import Icon from '../components/Icon.vue'
import PartyHud from '../components/PartyHud.vue'

// 한 화면에서: 1명이면 개인 추천, 2명 이상이면 파티 추천. 서버도 같은 API에서 1명일 때 개인 정보를 덧붙인다
const MAX_MEMBERS = 8
const members = ref([''])
// 로그인해서 스팀 프로필을 등록했으면 첫 칸 '나'에 넣어 둔다 (비어 있을 때만, 고쳐 써도 됨)
loadAccount().then(() => {
  const mine = account.value?.steam_profile
  if (mine && !members.value[0].trim()) members.value[0] = mine
})
const filters = ref(emptyFilters())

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
}

// 12/22 새 디자인: 오른쪽 보라 칸은 왼쪽 두 칸 높이에 맞춰 늘어난다 (CSS grid stretch). 기억해 둔 값은 화면이 뜬 뒤 채운다
onMounted(restore)
const result = ref(null)
const resultTop = ref(null)
const loading = ref(false)
const error = ref('')

// '+ 친구 추가'를 누르면 새 칸에 바로 쓸 수 있게 커서를 옮긴다
const memberBox = ref(null)
async function addMember() {
  members.value.push('')
  await nextTick()
  ;[...(memberBox.value?.querySelectorAll('input') || [])].at(-1)?.focus()
}
const filled = computed(() => members.value.filter((m) => m.trim()).length)
const solo = computed(() => result.value?.members.length === 1)
const who = (i) => (i === 0 ? '나' : `친구 ${i}`)
// 결과 제목 위 작은 글: '셋에게 맞는 게임 10개'
const COUNT = ['', '나에게', '둘에게', '셋에게', '넷에게', '다섯에게', '여섯에게', '일곱에게', '여덟에게']
const forWhom = computed(() => COUNT[result.value?.members.length] || '모두에게')
// 배너 그림: 추천 1위, 아직 없으면 이번 주 많이 고른 게임 → 지금 뜨는 게임 1위
const { data: home } = useLive(() => '/api/v1/home')
const banner = computed(() => result.value?.games[0] || home.value?.data.picks[0] || home.value?.data.trending[0])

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
    for (const g of games) if (by[g.app_id]?.discount_pct != null) g.discount_pct = by[g.app_id].discount_pct
    live.value = by
  } catch { /* 없어도 됨 */ }
}

async function submit() {
  const ids = members.value.map((m) => m.trim()).filter(Boolean)
  if (!ids.length) return (error.value = '스팀 ID나 프로필 주소를 한 명 이상 넣어 주세요')
  loading.value = true
  error.value = ''
  try {
    result.value = await recommend(ids, filters.value)
    ;[runId.value, chosen.value] = [uuid(), null]
    addLive(result.value)
    resultTop.value?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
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

  <div class="in forge">
    <div class="forge-main">
      <section class="pbox">
        <div class="bh">
          <h3>누가 하나요?</h3>
          <small>혼자면 내 계정만, 친구를 더하면 파티 추천이에요.<template v-if="account && !account.steam_profile">
            <RouterLink class="lk" to="/account">스팀 프로필 등록</RouterLink>하면 첫 칸이 채워져요.</template><template v-else-if="account === null">
            <RouterLink class="lk" to="/login">로그인</RouterLink>하면 첫 칸이 채워져요.</template></small>
        </div>
        <div ref="memberBox" class="mem">
          <label v-for="(_, i) in members" :key="i" class="mi" :class="{ me: i === 0, warn: STATUS[result?.members[i]?.status] }">
            <em>{{ who(i) }}</em>
            <input v-model="members[i]" :aria-label="`${who(i)} 스팀 ID 또는 프로필 주소`" placeholder="스팀 ID 또는 프로필 주소" />
            <small v-if="result?.members[i]?.status === 'playtime_hidden'" class="mwarn">시간 비공개</small>
            <small v-else-if="result?.members[i]?.status === 'private'" class="mwarn">비공개</small>
            <button v-if="i > 0" type="button" class="x" :aria-label="`${who(i)} 삭제`" @click="members.splice(i, 1)">✕</button>
          </label>
        </div>
        <div class="add">
          <button v-if="members.length < MAX_MEMBERS" type="button" @click="addMember">+ 친구 추가</button>
          <button type="button" class="forget" title="이 브라우저에 기억해 둔 스팀 ID와 조건을 지워요" @click="forget">입력 지우기</button>
        </div>
      </section>

      <FilterForm v-model="filters" />
    </div>

    <PartyHud :title="filled > 1 ? '파티 상태' : '혼자 찾기'" :filters="filters" :count="filled" :max="MAX_MEMBERS">
      <button class="go" :disabled="loading" @click="submit">{{ loading ? '추천 중…' : '▶ 게임 추천 받기' }}</button>
      <small class="go-note">{{ loading ? 'AI가 고르는 중이에요. 처음엔 20초쯤 걸려요.' : '처음엔 20초쯤 걸려요' }}</small>
      <p v-if="error" class="error hud-err" role="alert">{{ error }}</p>
    </PartyHud>
  </div>

  <section v-if="result" ref="resultTop" class="sec in results">
    <div class="shead">
      <div>
        <p class="k2">{{ forWhom }} 맞는 게임 {{ result.games.length }}개</p>
        <h2>{{ solo ? '새로 해 볼 만한 게임' : '추천 결과' }}<Icon class="arrow-ne" name="ne" :size="17" /></h2>
      </div>
      <p class="mnotes">
        <template v-for="(m, i) in result.members" :key="i"><span v-if="STATUS[m.status]" class="note">{{ who(i) }} · {{ STATUS[m.status] }}</span></template>
      </p>
    </div>
    <p v-if="!result.games.length" class="status-box">조건에 맞는 게임이 없어요. 조건을 조금 풀어 보세요.</p>
    <ol v-else class="rcards">
      <GameCard v-for="(g, i) in result.games" :key="g.app_id" :game="g" :live="live[g.app_id]" :feature="i === 0" :class="{ chosen: chosen === g.app_id }">
        <template #badge>{{ solo ? rankLabel(g) : `#${i + 1}` }}</template>
        <template #action>
          <button class="pick" :class="{ on: chosen === g.app_id }" :aria-pressed="chosen === g.app_id" :disabled="choosing" @click="choose(g)">
            {{ chosen === g.app_id ? '✓ 이 게임으로 정했어요' : '이 게임으로 할게요' }}
          </button>
        </template>
      </GameCard>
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
.party-hero .phero-bg { left: auto; width: min(1100px, 80%); right: -120px; }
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
.rcard { position: relative; height: 520px; border-radius: 18px; overflow: hidden; background: var(--panel); }
.rcard.feat { grid-column: 1 / -1; height: 500px; border-radius: 22px; margin-bottom: 2px; }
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
.feat .ov { left: 44px; bottom: 42px; right: auto; width: min(560px, 100% - 88px); }
.ov .lab { color: var(--violet-ink); font-weight: 500; }
.nm { font: 700 24px/1.25 var(--font); }
.nm a:hover { text-decoration: underline; text-underline-offset: 4px; }
.feat .nm { font-size: 46px; line-height: 1.2; margin: 6px 0 12px; letter-spacing: -.02em; }
.ov .key { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; color: var(--soft); font-size: 13.5px; margin: 6px 0 10px; }
.feat .ov .key { font-size: 16px; }
.ov .key b { color: var(--ink); font-weight: 500; }
.lvt { color: #FF8A9B; }
:root[data-theme='light'] .lvt { color: #D0153A; }
.tg { display: flex; gap: 6px; flex-wrap: wrap; }
.tg i { font-style: normal; font-size: 12.5px; background: var(--chip); backdrop-filter: blur(4px); border-radius: 20px; padding: 2px 11px; color: var(--soft); }
.feat .tg { margin: 14px 0 16px; }
.ov .why { font-size: 14px; line-height: 1.6; color: var(--soft); margin: 12px 0 16px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.feat .ov .why { font-size: 17px; line-height: 1.7; border-left: 3px solid var(--violet2); padding-left: 16px; -webkit-line-clamp: 4; }
.rc-act { display: flex; gap: 10px; }
.pick { flex: 1; border: 0; text-align: center; border-radius: 30px; padding: 10px; font-weight: 500; font-size: 14.5px; background: var(--chip); color: var(--ink); backdrop-filter: blur(4px); }
.pick:hover { box-shadow: inset 0 0 0 1px var(--line2); }
.pick.on { background: var(--violet); color: #fff; }
.feat .pick { flex: none; padding: 13px 28px; font-size: 16px; background: var(--violet); color: #fff; }
.feat .pick.on { background: #5A14AE; }
.how { text-align: center; color: var(--muted); margin-top: 34px; font-size: 14px; }

@media (max-width: 1000px) {
  .forge { grid-template-columns: minmax(0, 1fr); }
  .rcards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .mem, .fg { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 720px) {
  .party-hero .phero-bg { width: 100%; right: 0; }
  .party-hero h1 { font-size: 34px; }
  .rcards { grid-template-columns: minmax(0, 1fr); }
  .rcard.feat { height: 560px; }
  .feat .nm { font-size: 32px; }
  .feat .ov { left: 22px; width: auto; right: 22px; bottom: 22px; }
  .ask { flex-direction: column; }
}
</style>
