<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { account, loadAccount } from '../account'
import { emptyFilters, get, post, recommend, STATUS } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import PageHead from '../components/PageHead.vue'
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
onMounted(async () => { await measure(); restore(); wide.addEventListener('change', measure) })
onBeforeUnmount(() => wide.removeEventListener('change', measure))
const result = ref(null)
const loading = ref(false)
const error = ref('')

const filled = computed(() => members.value.filter((m) => m.trim()).length)
const solo = computed(() => result.value?.members.length === 1)
const who = (i) => (i === 0 ? '나' : `친구 ${i}`)

// 넣은 스팀 주소를 닉네임으로 보여 준다. members에는 넣은 그대로 두고, 칸을 누르면 다시 주소가 보여 고칠 수 있다
const names = ref({}) // 넣은 글 → 닉네임 (못 찾으면 null, 그때는 넣은 글 그대로)
const editing = ref(null)
const shown = (i) => (editing.value === i ? null : names.value[members.value[i].trim()])
watch([members, editing], () => members.value.forEach((m, i) => {
  const text = m.trim()
  if (!text || editing.value === i || text in names.value) return
  names.value[text] = null
  post('/api/recommend/profile/', { profile: text }).then((d) => (names.value[text] = d.nickname)).catch(() => {})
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
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <PageHead label="추천" title="같이 할 게임, 혼자 할 게임.">
    내 스팀 계정만 넣으면 나에게 맞는 게임을, 친구를 더하면 모두의 취향에 맞는 게임을 골라 드려요.
  </PageHead>

  <div class="forge">
  <div ref="left" class="forge-main">
  <section>
    <!-- 안내는 제목 오른쪽 한 줄 (칸이 길어지지 않게) -->
    <div class="cond-head">
      <h3>누가 하나요?</h3>
      <span class="hint">혼자면 내 계정만, 친구를 더하면 파티 추천이에요.<template v-if="account && !account.steam_profile">
        <RouterLink to="/account">스팀 프로필 등록</RouterLink>하면 첫 칸이 채워져요.</template><template v-else-if="account === null">
        <RouterLink to="/login">로그인</RouterLink>하면 첫 칸이 채워져요.</template></span>
    </div>
    <div v-for="(_, i) in members" :key="i" class="row">
      <input :value="shown(i) ?? members[i]" :class="{ named: shown(i) }" :title="shown(i) ? members[i] : null"
        :aria-label="`${who(i)}: 스팀 ID 또는 프로필 주소`" :placeholder="`${who(i)}: 스팀 ID 또는 프로필 주소`"
        @focus="editing = i" @blur="editing = null" @input="members[i] = $event.target.value" @keydown.enter="$event.target.blur()" />
      <button v-if="i > 0" class="ghost" @click="members.splice(i, 1)" :aria-label="`${who(i)} 삭제`">✕</button>
    </div>
    <div class="row add-row">
      <button v-if="members.length < MAX_MEMBERS" class="ghost add" @click="members.push('')">+ 친구 추가</button>
      <button class="ghost add forget" type="button" title="이 브라우저에 기억해 둔 스팀 ID와 조건을 지워요" @click="forget">입력 지우기</button>
    </div>
  </section>

  <FilterForm v-model="filters" />
  </div>

  <PartyHud :style="hudHeight ? { minHeight: `${hudHeight}px` } : null" :title="filled > 1 ? '파티 상태' : '혼자 찾기'" :filters="filters" :count="filled" :max="MAX_MEMBERS">
    <button class="primary" :disabled="loading" @click="submit">
      {{ loading ? '추천 중… (처음엔 20초쯤 걸려요)' : '▶ 게임 추천 받기' }}
    </button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </PartyHud>
  </div>

  <!-- 결과가 나오기 전 아래 칸: 쓰는 순서 세 단계 (12/22) -->
  <ol v-if="!result && !loading" class="how3" aria-label="추천 받는 순서">
    <li><p class="how3-t"><span class="step">1</span><b>누가 할지 넣어요</b></p><small>내 스팀 ID를 넣고, 친구와 하면 "+ 친구 추가"로 최대 8명까지 더해요. 프로필이 공개여야 기록을 읽을 수 있어요.</small></li>
    <li><p class="how3-t"><span class="step">2</span><b>조건을 넣어요</b></p><small>말로 쓰고 "조건으로 바꾸기"를 누르거나 "세부 조건"에서 직접 골라요. 비워 두면 전체에서 골라요.</small></li>
    <li><p class="how3-t"><span class="step">3</span><b>추천 받기를 눌러요</b></p><small>누르면 AI가 모두에게 맞는 게임을 골라 이유와 함께 보여 줘요. 처음엔 20초쯤 걸려요.</small></li>
  </ol>

  <template v-if="result">
    <section>
      <h3>{{ solo ? '새로 해 볼 만한 게임' : '추천 결과' }}</h3>
      <ul class="notes">
        <template v-for="(m, i) in result.members" :key="i">
          <li v-if="STATUS[m.status]">{{ who(i) }} · {{ STATUS[m.status] }}</li>
        </template>
      </ul>
      <p v-if="!result.games.length" class="sub">조건에 맞는 게임이 없어요. 조건을 조금 풀어 보세요.</p>
      <p v-else class="hint" role="status">{{ chosen ? '골랐어요! 다시 누르면 취소돼요. 고른 게임은 홈의 "파티픽에서 많이 고르는 게임"에 모여요.' : '할 게임을 정하면 "이 게임으로 할게요"를 눌러 주세요.' }}</p>
      <ol class="cards">
        <GameCard v-for="(g, i) in result.games" :key="g.app_id" :game="g" :live="live[g.app_id]" :class="{ chosen: chosen === g.app_id }">
          <template #badge>{{ solo ? rankLabel(g) : `#${i + 1}` }}</template>
          <template #action>
            <button class="pick" :class="{ on: chosen === g.app_id }" :aria-pressed="chosen === g.app_id" :disabled="choosing" @click="choose(g)">
              {{ chosen === g.app_id ? '✓ 이 게임으로 정했어요' : '이 게임으로 할게요' }}
            </button>
          </template>
        </GameCard>
      </ol>
    </section>

    <section v-if="solo && result.backlog?.length">
      <h3>사 두고 덜 해 본 게임</h3>
      <p class="sub">다른 보유자보다 적게 플레이한 게임 중 취향에 가까운 순서예요.</p>
      <ol class="cards">
        <GameCard v-for="g in result.backlog" :key="g.app_id" :game="g" :live="live[g.app_id]" />
      </ol>
    </section>
  </template>
</template>
