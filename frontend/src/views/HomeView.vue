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
    <h2>혼자 또는 친구 2~8명, 오늘 뭐 하지?</h2>
    <p class="sub">플레이 기록으로 취향을 읽고, 모두에게 맞는 게임을 골라 드려요.</p>
    <RouterLink class="cta" to="/party">친구랑 찾기</RouterLink>
    <RouterLink class="cta second" to="/me">혼자 찾기</RouterLink>
  </section>

  <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
  <p v-if="!data && !error" class="sub">불러오는 중…</p>

  <template v-if="data">
    <section>
      <h2>지금 뜨는 게임</h2>
      <p class="sub">
        시청자가 {{ BASELINE[data.meta.baseline] || '평소' }}보다 크게 늘어난 게임이에요.
        <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
        <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
      </p>
      <p v-if="!data.data.trending.length">지금 눈에 띄게 오르는 게임이 없어요.</p>
      <ol class="cards">
        <li v-for="g in data.data.trending" :key="g.app_id">
          <RouterLink :to="{ path: '/trends', query: { game: g.app_id } }">
            <img v-if="g.header_image" :src="g.header_image" alt="" loading="lazy" />
            <span v-else class="noimg">이미지 없음</span>
            <b class="clip">{{ g.name || '이름 확인 중' }}</b>
            <span><TrendBadge :trend="g.trend" /></span>
            <span class="sub">시청자 {{ num(g.trend.viewers_now) }} · 동접 {{ num(g.trend.players_now) }}</span>
            <LineChart mini :points="viewers(g)" />
          </RouterLink>
        </li>
      </ol>
    </section>

    <section v-if="data.data.sales.length">
      <h2>방금 할인 시작</h2>
      <ul class="lines">
        <li v-for="g in data.data.sales" :key="g.app_id">
          <a :href="store(g)" target="_blank" rel="noopener noreferrer">{{ g.name || '이름 확인 중' }}</a>
          <span><b>-{{ Math.round(g.discount_pct * 100) }}%</b> {{ won(g.price_krw) }}</span>
          <span class="sub">{{ clock(g.detected_at) }}</span>
        </li>
      </ul>
    </section>

    <section v-if="data.data.picks.length">
      <h2>파티픽에서 많이 고르는 게임</h2>
      <ol class="lines">
        <li v-for="g in data.data.picks" :key="g.app_id">
          <a :href="store(g)" target="_blank" rel="noopener noreferrer">{{ g.name || '이름 확인 중' }}</a>
          <span>최근 7일 {{ num(g.final_picks_7d) }}번 선택</span>
        </li>
      </ol>
    </section>
  </template>
</template>
