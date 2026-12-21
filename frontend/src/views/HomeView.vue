<script setup>
import { BASELINE, clock, num, useLive, won } from '../api'
import LineChart from '../components/LineChart.vue'
import TrendBadge from '../components/TrendBadge.vue'

const { data, error, load } = useLive(() => '/api/v1/home')
const store = (g) => `https://store.steampowered.com/app/${g.app_id}`
const viewers = (g) => g.series.map((p) => ({ at: p.at, value: p.viewers }))
</script>

<template>
  <section class="hero">
    <div>
      <b>혼자 또는 친구 2~8명, 오늘 뭐 하지?</b>
      <p>플레이 기록으로 취향을 읽고, 모두에게 맞는 게임을 골라 드려요.</p>
    </div>
    <div class="row">
      <RouterLink class="search" to="/party">친구랑 찾기</RouterLink>
      <RouterLink class="btn2" to="/me">혼자 찾기</RouterLink>
    </div>
  </section>

  <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
  <section v-if="!data && !error" class="st-box">불러오는 중…</section>

  <div v-if="data" class="home-grid">
    <section>
      <h3><i class="ld" />지금 뜨는 게임</h3>
      <p class="recent">
        시청자가 {{ BASELINE[data.meta.baseline] || '평소' }}보다 크게 늘어난 게임이에요 ·
        <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
        <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
      </p>
      <p v-if="!data.data.trending.length" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
      <RouterLink v-for="(g, i) in data.data.trending" :key="g.app_id" class="tr-row"
        :to="{ path: '/trends', query: { game: g.app_id } }">
        <span class="tr-rank">{{ g.rank ?? i + 1 }}</span>
        <img v-if="g.header_image" :src="g.header_image" alt="" loading="lazy" />
        <span v-else class="noimg">이미지 없음</span>
        <span class="tr-main">
          <b>{{ g.name || '이름 확인 중' }}</b>
          <TrendBadge :trend="g.trend" />
          <small>시청자 <span class="num">{{ num(g.trend.viewers_now) }}</span> · 동접 <span class="num">{{ num(g.trend.players_now) }}</span></small>
        </span>
        <LineChart mini :points="viewers(g)" />
      </RouterLink>
    </section>

    <div class="side">
      <section v-if="data.data.picks.length">
        <h3>파티픽에서 많이 고르는 게임</h3>
        <ol class="lines">
          <li v-for="(g, i) in data.data.picks" :key="g.app_id" class="lite-row">
            <a :href="store(g)" target="_blank" rel="noopener noreferrer">{{ i + 1 }}. {{ g.name || '이름 확인 중' }}</a>
            <small>최근 7일 {{ num(g.final_picks_7d) }}번 선택</small>
          </li>
        </ol>
      </section>

      <section v-if="data.data.sales.length">
        <h3>방금 할인 시작</h3>
        <ul class="lines">
          <li v-for="g in data.data.sales" :key="g.app_id" class="lite-row">
            <a :href="store(g)" target="_blank" rel="noopener noreferrer">{{ g.name || '이름 확인 중' }}</a>
            <span><span class="money off">-{{ Math.round(g.discount_pct * 100) }}%</span><span class="money">{{ won(g.price_krw) }}</span> <small>{{ clock(g.detected_at) }}</small></span>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>
