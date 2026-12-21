<script setup>
import { computed } from 'vue'
import { BASELINE, clock, num, useLive, won } from '../api'
import LineChart from '../components/LineChart.vue'
import PageHead from '../components/PageHead.vue'
import TrendBadge from '../components/TrendBadge.vue'

const { data, error, load } = useLive(() => '/api/v1/home')
const store = (g) => `https://store.steampowered.com/app/${g.app_id}`
const viewers = (g) => g.series.map((p) => ({ at: p.at, value: p.viewers }))
const top = computed(() => data.value?.data.trending[0])
// 평소 대비 배율을 12칸 막대로: 10배 이상이면 꽉 참
const cells = computed(() => Math.round((Math.min(top.value?.trend.viewer_ratio ?? 0, 10) / 10) * 12))
</script>

<template>
  <section class="hero2">
    <div class="hero-text">
      <p class="lg"><span class="lg-ai">AI 추천</span><span class="lg-rt"><i class="ld" />실시간</span></p>
      <h1>오늘 같이 할<br /><span>게임</span>을<br />한 번에.</h1>
      <p class="hero-sub">혼자 또는 친구 2~8명, 오늘 뭐 하지? 스팀 플레이 기록으로 취향을 읽고, 모두에게 맞는 게임을 골라 드려요.</p>
      <div class="row">
        <RouterLink class="search" to="/party">▶ 친구랑 찾기</RouterLink>
        <RouterLink class="btn2" to="/me">혼자 찾기</RouterLink>
      </div>
      <dl class="stats">
        <div><dt>2~8명</dt><dd>파티 인원</dd></div>
        <div><dt>3곳</dt><dd>방송 플랫폼</dd></div>
        <div><dt>1분</dt><dd>트렌드 갱신</dd></div>
      </dl>
    </div>

    <div class="win">
      <div class="win-bar"><i /><i /><i /><span>지금 1위 // 실시간</span></div>
      <div class="win-body">
        <p v-if="!data" class="sub">{{ error || '불러오는 중…' }}</p>
        <p v-else-if="!top" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
        <template v-else>
          <RouterLink class="win-game" :to="{ path: '/trends', query: { game: top.app_id } }">
            <img v-if="top.header_image" :src="top.header_image" alt="" />
            <b>{{ top.name || '이름 확인 중' }}</b>
          </RouterLink>
          <p class="mrow"><span>평소 대비 시청자</span><b class="num">{{ top.trend.viewer_ratio?.toFixed(1) ?? '-' }}배</b></p>
          <span class="meter coin"><i v-for="n in 12" :key="n" :class="{ on: n <= cells }" /></span>
          <div class="boxes">
            <div><b class="num">{{ num(top.trend.viewers_now) }}</b><small>시청자</small></div>
            <div><b class="num">{{ num(top.trend.players_now) }}</b><small>동접</small></div>
            <div><b class="num">{{ clock(data.meta.updated_at) }}</b><small>갱신</small></div>
          </div>
        </template>
      </div>
    </div>
  </section>

  <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>

  <template v-if="data">
    <PageHead label="실시간" tone="coin" title="지금 뜨는 게임">
      시청자가 {{ BASELINE[data.meta.baseline] || '평소' }}보다 크게 늘어난 게임이에요.
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
    </PageHead>

    <div class="home-grid">
      <section>
        <h3><i class="ld" />급상승 순위</h3>
        <p v-if="!data.data.trending.length" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
        <div class="tr-list">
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
        </div>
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

  <div class="cta">
    <div>
      <h2><span>시작</span>을 누르면<br />파티가 모여요.</h2>
      <p>스팀 ID만 넣으면 돼요. 가입도, 설치도 없어요.</p>
    </div>
    <div class="cta-btns">
      <RouterLink class="search" to="/party">▶ 친구랑 찾기</RouterLink>
      <RouterLink class="btn2" to="/me">혼자 찾기</RouterLink>
    </div>
  </div>
</template>
