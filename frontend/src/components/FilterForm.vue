<script setup>
import { computed, ref, watch } from 'vue'
import { filterChips, get, post } from '../api'

const filters = defineModel({ required: true })
const query = ref('')
const loading = ref(false)
const error = ref('')

// 리뷰 500개 이상 게임에서 많이 붙은 태그 중 파티 고르기에 쓸 만한 것 (12/21, games.parquet tags_ko)
const TAGS = ['협동', '온라인 협동', '멀티플레이어', 'PvP', '생존', '오픈 월드', '샌드박스', '슈팅', '1인칭 슈팅', '전략',
  'RPG', '액션', '어드벤처', '퍼즐', '공포', '캐주얼', '귀여운', '유머', '릴랙싱', '초고난도', '판타지', '공상과학', '경영', '시뮬레이션']
// 태그 자동완성: 세부 조건을 처음 열 때 한 번 받는다. 쉼표로 이어 쓰므로 마지막 낱말만 바꾼 값을 후보로 준다
const allTags = ref([])
const suggest = (s) => {
  const head = s.includes(',') ? s.slice(0, s.lastIndexOf(',') + 1) + ' ' : ''
  return allTags.value.map((t) => head + t)
}
const unknown = computed(() => (allTags.value.length ? [...split(filters.value.tags), ...split(filters.value.exclude_tags)].filter((t) => !allTags.value.includes(t)) : []))
const PRICE_MAX = 60000 // 슬라이더 끝 = 제한 없음

const open = ref(false)
watch(open, (v) => { if (v && !allTags.value.length) get('/api/recommend/tags/').then((d) => (allTags.value = d.tags)).catch(() => {}) })
const active = computed(() => {
  const f = filters.value
  return [f.players, f.max_price != null, f.free_only, f.korean].filter(Boolean).length + split(f.tags).length + split(f.exclude_tags).length
})

const price = computed({
  get: () => filters.value.max_price ?? PRICE_MAX,
  set: (v) => (filters.value.max_price = +v >= PRICE_MAX ? null : +v),
})
const priceLabel = computed(() =>
  filters.value.max_price == null ? '제한 없음' : filters.value.max_price === 0 ? '무료만' : `${filters.value.max_price.toLocaleString()}원 이하`)

// 태그 칩: 한 번 누르면 포함, 두 번 누르면 제외, 세 번 누르면 해제. 값은 지금처럼 쉼표 문자열로 둔다
const split = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)
const stateOf = (t) => (split(filters.value.tags).includes(t) ? 'in' : split(filters.value.exclude_tags).includes(t) ? 'out' : '')
function cycle(t) {
  const f = filters.value
  const was = stateOf(t)
  const inc = split(f.tags).filter((x) => x !== t)
  const exc = split(f.exclude_tags).filter((x) => x !== t)
  if (was === '') inc.push(t)
  if (was === 'in') exc.push(t)
  f.tags = inc.join(', ')
  f.exclude_tags = exc.join(', ')
}

// 문장에서 조건으로 못 담은 말 (ignored)과 문장으로 바뀌면서 빠진 전 조건 (removed)
const note = ref(null)
// 전 조건도 함께: 새 문장에 없는 값만 전 것으로 채우고 태그는 합친다
function combine() {
  const f = filters.value
  const b = note.value.before
  const out = [...new Set([...split(b.exclude_tags), ...split(f.exclude_tags)])]
  const inc = [...new Set([...split(b.tags), ...split(f.tags)])].filter((t) => !split(f.exclude_tags).includes(t))
  Object.assign(f, { players: f.players ?? b.players, korean: f.korean || b.korean, free_only: f.free_only || b.free_only,
    max_price: f.max_price ?? b.max_price, tags: inc.join(', '), exclude_tags: out.filter((t) => !inc.includes(t)).join(', ') })
  note.value = { ...note.value, applied: filterChips(f), removed: [] }
}
function undo() {
  Object.assign(filters.value, note.value.before)
  note.value = null
}

// 자연어 → 조건 칸 채우기. 사용자가 확인하고 고친 뒤 추천을 누르는 흐름
async function parse() {
  loading.value = true
  error.value = ''
  try {
    const { filters: f, ignored = [] } = await post('/api/recommend/parse/', { query: query.value })
    const before = { ...filters.value }
    open.value = true // 채운 조건을 바로 보이게
    Object.assign(filters.value, {
      players: f.players ?? null,
      korean: !!f.korean,
      max_price: f.max_price ?? null,
      free_only: !!f.free_only,
      tags: (f.tags || []).join(', '),
      exclude_tags: (f.exclude_tags || []).join(', '),
    })
    const now = filterChips(filters.value)
    const removed = filterChips(before).filter((c) => !now.includes(c))
    note.value = { applied: now, ignored, removed, before }
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <!-- AI로 말해서 조건 채우기는 늘 보이고, 세부 조건 칸만 접어 둔다. 걸린 조건 수는 접어도 보인다 -->
  <section>
    <div class="cond-head">
      <h3>조건</h3>
      <span class="hint">말로 쓰면 세부 조건을 채워 드려요. 확인하고 고친 뒤 추천을 눌러 주세요.</span>
    </div>
    <form class="row" @submit.prevent="parse">
      <input v-model="query" maxlength="300" placeholder="예: 넷이서 할 만원 이하 협동 게임, 공포는 빼고" />
      <button :disabled="!query.trim() || loading">{{ loading ? '해석 중…' : '조건으로 바꾸기' }}</button>
    </form>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div v-if="note" class="notes" role="status">
      <p v-if="note.applied.length">반영했어요: <b>{{ note.applied.join(', ') }}</b></p>
      <p v-else>조건으로 바꿀 말을 찾지 못했어요.</p>
      <p v-if="note.ignored.length">반영하지 못했어요: <b>{{ note.ignored.join(', ') }}</b>. 이런 조건은 아직 없어요.</p>
      <p v-if="note.removed.length">전에 걸린 조건이 빠졌어요: <b>{{ note.removed.join(', ') }}</b>
        <button type="button" class="ghost" @click="combine">전 조건도 함께 쓰기</button>
        <button type="button" class="ghost" @click="undo">되돌리기</button></p>
    </div>
  <details class="cond" :open="open" @toggle="open = $event.target.open">
    <summary><b>세부 조건 <small v-if="active" class="tag">{{ active }}개 걸림</small></b><span class="caret" aria-hidden="true">{{ open ? '▴ 접기' : '▾ 열기' }}</span></summary>
    <div class="field-grid">
      <label>인원
        <select v-model="filters.players">
          <option :value="null">제한 없음</option>
          <option v-for="n in 8" :key="n" :value="n">{{ n === 1 ? '1명 (혼자)' : `${n}명` }}</option>
          <!-- AI가 9명 이상을 채우면 그 값도 보이게 -->
          <option v-if="filters.players > 8" :value="filters.players">{{ filters.players }}명</option>
        </select>
      </label>
      <label>최대 가격
        <input v-model="price" type="range" min="0" :max="PRICE_MAX" step="1000" :aria-valuetext="priceLabel" />
        <b class="price-val">{{ priceLabel }}</b>
      </label>
      <label>꼭 있어야 할 태그 <input v-model="filters.tags" list="tags-in" placeholder="아래에서 골라도 돼요" /></label>
      <label>빼고 싶은 태그 <input v-model="filters.exclude_tags" list="tags-out" placeholder="두 번 누르면 여기로 와요" /></label>
    </div>
    <datalist id="tags-in"><option v-for="t in suggest(filters.tags)" :key="t" :value="t" /></datalist>
    <datalist id="tags-out"><option v-for="t in suggest(filters.exclude_tags)" :key="t" :value="t" /></datalist>
    <p v-if="unknown.length" class="error row-error">스팀에 없는 태그예요: {{ unknown.join(', ') }}</p>
    <div class="tag-pick" role="group" aria-label="태그 고르기">
      <button v-for="t in TAGS" :key="t" type="button" class="tchip" :class="stateOf(t)"
        :aria-pressed="stateOf(t) === 'in'" @click="cycle(t)">
        {{ stateOf(t) === 'in' ? '+' : stateOf(t) === 'out' ? '−' : '' }}{{ t }}
      </button>
    </div>
    <p class="hint">한 번 누르면 <b>포함</b>, 두 번 누르면 <b>제외</b>, 세 번 누르면 해제돼요.</p>
    <div class="field-grid">
      <label class="check"><input v-model="filters.korean" type="checkbox" /> 한국어 지원</label>
      <label class="check"><input v-model="filters.free_only" type="checkbox" /> 무료 게임만</label>
    </div>
  </details>
  </section>
</template>
