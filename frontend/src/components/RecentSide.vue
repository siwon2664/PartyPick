<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useLive } from '../api'
import { invited, parties } from '../parties'
import MyParties from './MyParties.vue'

// 12/22 시험: 모든 화면 오른쪽 칸 (나무위키 '최근 변경'처럼). 좁은 화면에서는 CSS로 숨긴다.
// 위: 지금 뜨는 게임 1~5위 (급상승 1시간). 아래: 최근 일어난 일 (할인 시작·방송 급상승·다른 사람이 고른 게임)
const { data: top } = useLive(() => '/api/v1/trends?window=1h&limit=5')
// 10초마다 1위부터 차례로 이름이 위로 넘어간다 (실시간 검색어처럼). 순위 값은 1분마다 새로 받고, 그대로여도 넘어간다
const tick = ref(0)
const roll = setInterval(() => document.hidden || tick.value++, 10_000)
onBeforeUnmount(() => clearInterval(roll))
const { data: news } = useLive(() => '/api/v1/recent?limit=12')

// '○분 전'은 30초마다 다시 센다
const now = ref(Date.now())
const timer = setInterval(() => (now.value = Date.now()), 30_000)
onBeforeUnmount(() => clearInterval(timer))
const ago = (iso) => {
  const m = Math.max(0, Math.floor((now.value - Date.parse(iso)) / 60_000))
  if (m < 1) return '방금'
  if (m < 60) return `${m}분 전`
  if (m < 60 * 24) return `${Math.floor(m / 60)}시간 전`
  return `${Math.floor(m / 1440)}일 전`
}
const what = (x) => {
  if (x.kind === 'sale_start') return `할인 -${Math.round((x.value || 0) * 100)}% 시작`
  if (x.kind === 'surge') return `방송 급상승 · 평소의 ${(x.value || 0).toFixed(1)}배`
  return '누군가 이 게임으로 정했어요'
}
const ICON = { sale_start: '%', surge: '▲', pick: '★' }

// 오른쪽 칸은 본문의 첫 칸 (급상승·방송·동접은 순위표, 추천은 입력 칸)과 같은 높이에서 시작한다.
// 제목·기간 탭만큼 내려간 만큼 '최근 소식'을 줄여 칸 아래 끝은 그대로 둔다 (한 줄 약 49px)
const route = useRoute()
const offset = ref(0)
const measure = () => {
  const page = document.querySelector('.page')
  const first = page && [...page.children].find((e) => !e.matches('.phead, .toolbar') && e.offsetHeight > 0)
  offset.value = first ? Math.max(0, Math.round(first.getBoundingClientRect().top - page.getBoundingClientRect().top)) : 0
}
const hasParties = computed(() => ['/', '/party'].includes(route.path))
// 홈과 추천 화면에서는 '내 파티' 칸 높이 (머리말·안내 약 140px + 파티마다 50px, 다섯 개부터는 안에서 스크롤)만큼 더 줄인다
const mine = computed(() => (hasParties.value ? 140 + Math.min(parties.value.length, 5) * 50 + (invited.value.length ? 45 + Math.min(invited.value.length, 5) * 50 : 0) : 0))
const shown = computed(() => (news.value?.data || []).slice(0, Math.max(mine.value ? 3 : 6, 12 - Math.round((offset.value + mine.value) / 49))))
let ro
onMounted(() => {
  ro = new ResizeObserver(measure)
  const page = document.querySelector('.page')
  if (page) ro.observe(page)
  measure()
})
watch(() => route.path, () => nextTick(measure))
onBeforeUnmount(() => ro?.disconnect())
</script>

<template>
  <aside class="rside" aria-label="실시간 소식" :style="offset ? { marginTop: `${offset}px` } : null">
    <MyParties v-if="hasParties" class="rs-box" />
    <section class="rs-box">
      <h3 class="rs-head">지금 뜨는 게임</h3>
      <ol class="rs-top">
        <li v-for="(g, i) in top?.data || []" :key="i" :style="{ '--i': i }">
          <RouterLink :to="`/games/${g.app_id}`"><b>{{ g.rank }}</b><span class="rs-roll">
            <Transition name="roll" appear><span :key="`${g.app_id}-${tick}`" class="clip">{{ g.name || '이름 확인 중' }}</span></Transition>
          </span></RouterLink>
        </li>
      </ol>
    </section>

    <section class="rs-box">
      <h3 class="rs-head">
        최근 소식
        <RouterLink to="/trends" class="rs-more" aria-label="급상승 전체 보기">›</RouterLink>
      </h3>
      <p v-if="news && !news.data.length" class="rs-none">최근 소식이 없어요.</p>
      <ul class="rs-feed">
        <li v-for="x in shown" :key="`${x.kind}-${x.app_id}-${x.at}`" :class="x.kind">
          <RouterLink :to="`/games/${x.app_id}`">
            <i aria-hidden="true">{{ ICON[x.kind] }}</i>
            <span class="rs-txt"><span class="clip">{{ x.name || '이름 확인 중' }}</span><small>{{ what(x) }}</small></span>
            <time :datetime="x.at">{{ ago(x.at) }}</time>
          </RouterLink>
        </li>
      </ul>
    </section>
  </aside>
</template>
