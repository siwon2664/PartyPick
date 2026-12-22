<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { useLive } from '../api'

// 12/22 시험: 모든 화면 오른쪽 칸 (나무위키 '최근 변경'처럼). 좁은 화면에서는 CSS로 숨긴다.
// 위: 지금 뜨는 게임 1~5위 (급상승 1시간). 아래: 최근 일어난 일 (할인 시작·방송 급상승·다른 사람이 고른 게임)
const { data: top } = useLive(() => '/api/v1/trends?window=1h&limit=5')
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
</script>

<template>
  <aside class="rside" aria-label="실시간 소식">
    <section class="rs-box">
      <h3 class="rs-head"><span class="ld" aria-hidden="true" /> 지금 뜨는 게임</h3>
      <ol class="rs-top">
        <li v-for="g in top?.data || []" :key="g.app_id">
          <RouterLink :to="`/games/${g.app_id}`"><b>{{ g.rank }}</b><span class="clip">{{ g.name || '이름 확인 중' }}</span></RouterLink>
        </li>
      </ol>
    </section>

    <section class="rs-box">
      <h3 class="rs-head">
        <span class="ld" aria-hidden="true" /> 최근 소식
        <RouterLink to="/trends" class="rs-more" aria-label="급상승 전체 보기">›</RouterLink>
      </h3>
      <p v-if="news && !news.data.length" class="rs-none">최근 소식이 없어요.</p>
      <ul class="rs-feed">
        <li v-for="x in news?.data || []" :key="`${x.kind}-${x.app_id}-${x.at}`" :class="x.kind">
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
