<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { BASELINE, clock, num, trendLine, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import PageHead from '../components/PageHead.vue'
import RollText from '../components/RollText.vue'
import TrendBadge from '../components/TrendBadge.vue'

const { data, error, load } = useLive(() => '/api/v1/home')
// 12/22 시험: 지금 스팀 접속자 합과 방송 시청자 합
const { data: totals } = useLive(() => '/api/v1/trends/genres')

// 순위 줄 포스터: 세로 이미지(library_600x900) → 없으면 가로 대표 이미지 → 없으면 대체 표지
const poster = (g) => [`https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${g.app_id}/library_600x900.jpg`, g.header_image]
const row = ref(null)
// 화살표는 한 화면 (5칸 + 간격)씩 넘긴다. 처음·끝에서는 그쪽 화살표를 숨긴다
const slide = (dir) => row.value?.scrollBy({ left: dir * (row.value.clientWidth + 16), behavior: 'smooth' })
const atStart = ref(true)
const atEnd = ref(true)
const edges = () => {
  const r = row.value
  if (!r) return
  atStart.value = r.scrollLeft < 8
  atEnd.value = r.scrollLeft + r.clientWidth > r.scrollWidth - 8
}
// 뒤로 가기로 돌아오면 저장해 둔 응답이 바로 그려져서 개수가 바뀌지 않는다: 줄이 생길 때와 크기가 바뀔 때도 다시 잰다
watch([row, () => data.value?.data.trending.length], edges, { immediate: true, flush: 'post' })
let ro
onMounted(() => { ro = new ResizeObserver(edges); watch(row, (r, old) => { if (old) ro.unobserve(old); if (r) ro.observe(r) }, { immediate: true }) })
onBeforeUnmount(() => ro?.disconnect())
const top = computed(() => data.value?.data.trending[0])
// 평소 대비 배율을 12칸 막대로: 10배 이상이면 꽉 참
const cells = computed(() => Math.round((Math.min(top.value?.trend.rise_ratio ?? top.value?.trend.viewer_ratio ?? 0, 10) / 10) * 12))
</script>

<template>
  <section class="hero2">
    <div class="hero-text">
      <h1>오늘 같이 할<br /><span>게임</span>을<br />한 번에.</h1>
      <p class="hero-sub">혼자 또는 친구 2~8명, 오늘 뭐 하지? 스팀 플레이 기록으로 취향을 읽고, 모두에게 맞는 게임을 골라 드려요.</p>
      <p v-if="totals?.meta.players_total" class="live-total">지금 스팀에서 <b class="num"><RollText :text="num(totals.meta.players_total)" /></b>명이 게임 중,
        방송은 <b class="num" style="--i: 1"><RollText :text="num(totals.meta.viewers_total)" /></b>명이 보고 있어요.</p>
      <div class="row">
        <RouterLink class="search" to="/party">▶ 게임 찾기</RouterLink>
      </div>
    </div>

    <div class="win">
      <div class="win-bar"><span>지금 1위 // 실시간</span></div>
      <div class="win-body">
        <p v-if="!data" class="sub">{{ error || '불러오는 중…' }}</p>
        <p v-else-if="!top" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
        <template v-else>
          <RouterLink class="win-game" :to="`/games/${top.app_id}`">
            <GameImg :src="top.header_image" :name="top.name" :id="top.app_id" :lazy="false" />
            <b>{{ top.name || '이름 확인 중' }}</b>
          </RouterLink>
          <p class="mrow"><span>{{ top.trend.rise_basis === 'yesterday' ? '어제 이 시간 대비' : '평소 대비' }} {{ top.trend.status === 'players' ? '동접' : '시청자' }}</span><b class="num">{{ (top.trend.rise_ratio ?? top.trend.viewer_ratio)?.toFixed(1) ?? '-' }}배</b></p>
          <span class="meter coin"><i v-for="n in 12" :key="n" :class="{ on: n <= cells }" /></span>
          <div class="boxes">
            <div><b class="num"><RollText :text="num(top.trend.viewers_now)" /></b><small>시청자</small></div>
            <div style="--i: 1"><b class="num"><RollText :text="num(top.trend.players_now)" /></b><small>동접</small></div>
            <div><b class="num">{{ clock(data.meta.updated_at) }}</b><small>갱신</small></div>
          </div>
        </template>
      </div>
    </div>
  </section>

  <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>

  <template v-if="data">
    <PageHead label="실시간" tone="coin" title="지금 뜨는 게임">
      방송 시청자나 스팀 동접이 {{ BASELINE[data.meta.baseline] || '평소' }}보다 크게 늘어난 게임이에요.
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
    </PageHead>

    <section class="top10">
      <p v-if="!data.data.trending.length" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
      <div class="t10-wrap">
        <button v-show="!atStart" class="t10-arrow prev" aria-label="이전 게임들" @click="slide(-1)">‹</button>
        <ol ref="row" class="t10" @scroll.passive="edges">
          <li v-for="(g, i) in data.data.trending" :key="g.app_id" :style="{ '--i': i }">
            <RouterLink class="t10-item" :to="`/games/${g.app_id}`" :aria-label="`${g.rank ?? i + 1}위 ${g.name || ''}`">
              <span class="t10-no" aria-hidden="true">{{ g.rank ?? i + 1 }}</span>
              <span v-tilt class="t10-poster">
                <GameImg :src="poster(g)" :name="g.name" :id="g.app_id" />
              </span>
            </RouterLink>
            <div class="t10-info">
              <b class="clip">{{ g.name || '이름 확인 중' }}</b>
              <span v-if="g.discount_pct > 0" class="sale-tag">할인 -{{ Math.round(g.discount_pct * 100) }}%</span>
              <TrendBadge :trend="g.trend" />
              <small v-if="trendLine(g.trend)"><RollText :text="trendLine(g.trend)" /></small>
            </div>
          </li>
        </ol>
        <button v-show="!atEnd" class="t10-arrow next" aria-label="다음 게임들" @click="slide(1)">›</button>
      </div>
    </section>

    <div class="side side-row">
      <section v-if="data.data.picks.length">
        <h3>파티픽에서 많이 고르는 게임</h3>
        <ol class="lines">
          <li v-for="(g, i) in data.data.picks" :key="g.app_id" class="lite-row">
            <RouterLink :to="`/games/${g.app_id}`">{{ i + 1 }}. {{ g.name || '이름 확인 중' }}</RouterLink>
            <small>최근 7일 {{ num(g.final_picks_7d) }}번 선택</small>
          </li>
        </ol>
      </section>

      <section v-if="data.data.sales.length">
        <h3>방금 할인 시작</h3>
        <ul class="sale-grid">
          <li v-for="g in data.data.sales.slice(0, 5)" :key="g.app_id"><!-- 한 줄에 5개 -->
            <RouterLink v-tilt class="sale" :to="`/games/${g.app_id}`">
              <span class="sale-img">
                <GameImg :src="g.header_image" :name="g.name" :id="g.app_id" />
                <b class="sale-off">-{{ Math.round(g.discount_pct * 100) }}%</b>
              </span>
              <span class="sale-body">
                <b class="clip">{{ g.name || '이름 확인 중' }}</b>
                <span class="sale-meta"><span class="money">{{ won(g.price_krw) }}</span><small>{{ clock(g.detected_at) }} 시작</small></span>
              </span>
            </RouterLink>
          </li>
        </ul>
      </section>
    </div>
  </template>

  <div class="cta">
    <div>
      <h2><span>시작</span>을 누르면<br />파티가 모여요.</h2>
      <p>스팀 ID만 넣으면 돼요. 가입하면 내 프로필이 첫 칸에 미리 채워져요.</p>
    </div>
    <div class="cta-btns">
      <RouterLink class="search" to="/party">▶ 게임 찾기</RouterLink>
    </div>
  </div>
</template>
