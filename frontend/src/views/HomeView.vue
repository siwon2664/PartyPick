<script setup>
import { computed, reactive, ref } from 'vue'
import { BASELINE, clock, num, useLive, won } from '../api'
import PageHead from '../components/PageHead.vue'
import TrendBadge from '../components/TrendBadge.vue'

const { data, error, load } = useLive(() => '/api/v1/home')
const store = (g) => `https://store.steampowered.com/app/${g.app_id}`

// 순위 줄 포스터: 세로 이미지(library_600x900) → 없으면 가로 대표 이미지 → 없으면 이름 칸
const tries = reactive({})
const src = (g) => [`https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${g.app_id}/library_600x900.jpg`, g.header_image][tries[g.app_id] || 0]
const fail = (g) => (tries[g.app_id] = (tries[g.app_id] || 0) + 1)
const row = ref(null)
const slide = (dir) => row.value?.scrollBy({ left: dir * row.value.clientWidth * 0.8, behavior: 'smooth' })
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
        <RouterLink class="search" to="/party">▶ 게임 찾기</RouterLink>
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

    <section class="top10">
      <h3><i class="ld" />급상승 순위</h3>
      <p v-if="!data.data.trending.length" class="sub">지금 눈에 띄게 오르는 게임이 없어요.</p>
      <div class="t10-wrap">
        <button class="t10-arrow prev" aria-label="이전 게임들" @click="slide(-1)">‹</button>
        <ol ref="row" class="t10">
          <li v-for="(g, i) in data.data.trending" :key="g.app_id">
            <RouterLink class="t10-item" :to="{ path: '/trends', query: { game: g.app_id } }" :aria-label="`${g.rank ?? i + 1}위 ${g.name || ''}`">
              <span class="t10-no" aria-hidden="true">{{ g.rank ?? i + 1 }}</span>
              <span class="t10-poster">
                <img v-if="src(g)" :src="src(g)" alt="" loading="lazy" @error="fail(g)" />
                <span v-else class="noimg">{{ g.name || '이미지 없음' }}</span>
              </span>
            </RouterLink>
            <div class="t10-info">
              <b class="clip">{{ g.name || '이름 확인 중' }}</b>
              <TrendBadge :trend="g.trend" />
              <small>시청자 <span class="num">{{ num(g.trend.viewers_now) }}</span> · 동접 <span class="num">{{ num(g.trend.players_now) }}</span></small>
            </div>
          </li>
        </ol>
        <button class="t10-arrow next" aria-label="다음 게임들" @click="slide(1)">›</button>
      </div>
    </section>

    <div class="side side-row">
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
        <ul class="sale-grid">
          <li v-for="g in data.data.sales" :key="g.app_id">
            <a class="sale" :href="store(g)" target="_blank" rel="noopener noreferrer">
              <span class="sale-img">
                <img v-if="g.header_image" :src="g.header_image" alt="" loading="lazy" />
                <span v-else class="noimg">이미지 없음</span>
                <b class="sale-off">-{{ Math.round(g.discount_pct * 100) }}%</b>
              </span>
              <span class="sale-body">
                <b class="clip">{{ g.name || '이름 확인 중' }}</b>
                <span class="sale-meta"><span class="money">{{ won(g.price_krw) }}</span><small>{{ clock(g.detected_at) }} 시작</small></span>
              </span>
            </a>
          </li>
        </ul>
      </section>
    </div>
  </template>

  <div class="cta">
    <div>
      <h2><span>시작</span>을 누르면<br />파티가 모여요.</h2>
      <p>스팀 ID만 넣으면 돼요. 가입도, 설치도 없어요.</p>
    </div>
    <div class="cta-btns">
      <RouterLink class="search" to="/party">▶ 게임 찾기</RouterLink>
    </div>
  </div>
</template>
