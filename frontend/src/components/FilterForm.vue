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
const PRICE_MAX = 60000 // 슬라이더 끝 = 제한 없음

const open = ref(false)
const split = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)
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

// 태그 칩: 한 번 누르면 포함, 두 번 누르면 제외, 세 번 누르면 해제. 값은 지금처럼 쉼표 문자열로 둔다.
// AI가 목록에 없는 태그를 채우면 그 칩도 뒤에 붙여 보여 준다 (12/22: 태그 입력 칸을 칩으로 합침)
const chips = computed(() => [...new Set([...TAGS, ...split(filters.value.tags), ...split(filters.value.exclude_tags)])])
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

// 목록에 없는 태그 찾기: 세부 조건을 처음 열 때 스팀 태그 이름을 한 번 받아 자동완성으로 보여 준다
const allTags = ref([])
const find = ref('')
const unknown = ref('')
watch(open, (v) => { if (v && !allTags.value.length) get('/api/recommend/tags/').then((d) => (allTags.value = d.tags)).catch(() => {}) })
function addTag() {
  const t = find.value.trim()
  unknown.value = t && allTags.value.length && !allTags.value.includes(t) ? t : ''
  if (!t || unknown.value) return
  if (stateOf(t) !== 'in') {
    filters.value.exclude_tags = split(filters.value.exclude_tags).filter((x) => x !== t).join(', ')
    filters.value.tags = [...split(filters.value.tags), t].join(', ')
  }
  find.value = ''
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
    note.value = { applied: now, ignored, removed: filterChips(before).filter((c) => !now.includes(c)), before }
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="pbox">
    <div class="bh">
      <h3>조건</h3>
      <small>말로 쓰면 세부 조건을 채워 드려요. 확인하고 고친 뒤 추천을 눌러 주세요.</small>
    </div>
    <form class="ask" @submit.prevent="parse">
      <span class="field-in"><input v-model="query" maxlength="300" aria-label="원하는 조건을 말로 쓰기" placeholder="예: 셋이서 할 협동 생존 게임, 한국어로, 공포는 빼고" /></span>
      <button class="btn ghost" :disabled="!query.trim() || loading">{{ loading ? '해석 중…' : '조건으로 바꾸기' }}</button>
    </form>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div v-if="note" class="ask-notes" role="status">
      <p v-if="note.applied.length">반영했어요: <b>{{ note.applied.join(', ') }}</b></p>
      <p v-else>조건으로 바꿀 말을 찾지 못했어요.</p>
      <p v-if="note.ignored.length" class="warn">반영하지 못했어요: <b>{{ note.ignored.join(', ') }}</b>. 이런 조건은 아직 없어요.</p>
      <p v-if="note.removed.length">전에 걸린 조건이 빠졌어요: <b>{{ note.removed.join(', ') }}</b>
        <button type="button" class="ghost" @click="combine">전 조건도 함께 쓰기</button>
        <button type="button" class="ghost" @click="undo">되돌리기</button></p>
    </div>
    <details class="cond" :open="open" @toggle="open = $event.target.open">
      <summary><b>세부 조건<template v-if="active"> · {{ active }}개 걸림</template></b><small>{{ open ? '· 접기' : '· 열기' }}</small></summary>
      <div class="fg">
        <label><small>인원</small>
          <select v-model="filters.players">
            <option :value="null">제한 없음</option>
            <option v-for="n in 8" :key="n" :value="n">{{ n === 1 ? '1명 (혼자)' : `${n}명` }}</option>
            <!-- AI가 9명 이상을 채우면 그 값도 보이게 -->
            <option v-if="filters.players > 8" :value="filters.players">{{ filters.players }}명</option>
          </select>
        </label>
        <label><small>최대 가격</small><b>{{ priceLabel }}</b>
          <input v-model="price" type="range" min="0" :max="PRICE_MAX" step="1000" :aria-valuetext="priceLabel" />
        </label>
        <div><small>그 밖</small>
          <label class="check"><input v-model="filters.korean" type="checkbox" /> 한국어 지원</label>
          <label class="check"><input v-model="filters.free_only" type="checkbox" /> 무료 게임만</label>
        </div>
      </div>
      <div class="tag-pick" role="group" aria-label="태그 고르기 (한 번 포함, 두 번 제외, 세 번 해제)">
        <button v-for="t in chips" :key="t" type="button" class="tc" :class="{ inc: stateOf(t) === 'in', exc: stateOf(t) === 'out' }" :aria-pressed="stateOf(t) === 'in'" @click="cycle(t)">
          {{ stateOf(t) === 'in' ? '+' : stateOf(t) === 'out' ? '−' : '' }}{{ t }}
        </button>
      </div>
      <form class="field-in tag-find" @submit.prevent="addTag"><input v-model="find" list="all-tags" aria-label="다른 태그 찾기" placeholder="다른 태그 찾기" @change="addTag" /></form>
      <datalist id="all-tags"><option v-for="t in allTags" :key="t" :value="t" /></datalist>
      <p v-if="unknown" class="error row-error" role="alert">스팀에 없는 태그예요: {{ unknown }}</p>
      <p class="hint">태그를 한 번 누르면 <b>포함</b>, 두 번 누르면 <b>제외</b>, 세 번 누르면 해제돼요.</p>
    </details>
  </section>
</template>
