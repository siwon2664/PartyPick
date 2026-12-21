<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { BASELINE, clock, num, trendLine, useLive } from '../api'
import LineChart from '../components/LineChart.vue'
import RankRow from '../components/RankRow.vue'
import PageHead from '../components/PageHead.vue'
import StreamList from '../components/StreamList.vue'
import TrendBadge from '../components/TrendBadge.vue'

const WINDOWS = { '1h': '1시간', '7d': '7일', '30d': '30일' }
const PLATFORMS = { all: '전체', twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const span = ref('1h')
const platform = ref('all')
// 처음엔 모두 접어 둔다. 홈에서 게임을 골라 왔을 때만 그 게임을 펼친다 (12/21)
const open = ref(Number(useRoute().query.game) || null)

const { data, error, load } = useLive(() => `/api/v1/trends?window=${span.value}&platform=${platform.value}&limit=10`)

// 펼친 그래프: 방송 급상승은 시청자만, 동접 급상승은 동접만, 둘 다 뜨는 중이거나 그 밖은 둘 다
const showViewers = (g) => g.trend.status !== 'players'
const showPlayers = (g) => g.trend.status !== 'stream'
const pick = (g, key) => g.series.map((p) => ({ at: p.at, value: p[key] }))
const day = (d) => `${+d.slice(5, 7)}월 ${+d.slice(8, 10)}일`
</script>

<template>
  <PageHead label="급상승" tone="coin" title="지금 뜨는 게임을 봐요.">방송 시청자와 스팀 접속자로 지금 뜨는 게임을 보여 드려요. 1분마다 새로 고쳐요.</PageHead>

  <div class="toolbar">
    <div class="tabs" role="group" aria-label="기간">
      <button v-for="(name, k) in WINDOWS" :key="k" :aria-pressed="span === k" @click="span = k">{{ name }}</button>
    </div>
    <div class="tabs" role="group" aria-label="방송 플랫폼">
      <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}</button>
    </div>
  </div>

  <section>
    <p v-if="data" class="recent">
      배율은 {{ BASELINE[data.meta.baseline] || '평소' }} 대비예요.
      <template v-if="span !== '1h' && data.meta.coverage_from">{{ day(data.meta.coverage_from) }}부터 모았어요.&nbsp;</template>
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
      <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
    </p>
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">지금은 크게 뜨는 게임이 없어요.</p>
<!-- 방송·동접 탭과 같은 머리줄. 막대는 1위 대비 상승 폭, 오른쪽은 어제 같은 시각 대비 동접 -->
    <div v-if="data?.data.length" class="rank row5 rank-head" aria-hidden="true">
      <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">상승 폭 (1위 대비)</span><span class="big">어제 대비 동접</span>
    </div>
    <ol v-if="data" class="ranks">
      <li v-for="g in data.data" :key="g.app_id">
        <button class="rank row5" :aria-expanded="open === g.app_id" @click="open = open === g.app_id ? null : g.app_id">
          <RankRow :g="g" :bar="g.trend.rise_ratio / (data.data[0].trend.rise_ratio || 1)">
            <template #badge><TrendBadge :trend="g.trend" /></template>
            <small v-if="trendLine(g.trend)">{{ trendLine(g.trend) }}</small>
          </RankRow>
        </button>
        <div v-if="open === g.app_id" class="detail">
          <div v-if="showViewers(g)" class="plats">
            <span v-for="p in g.platforms" :key="p.platform" class="chip">
              {{ PLATFORMS[p.platform] }} <b>{{ num(p.viewers_now) }}</b><template v-if="p.viewer_ratio != null"> · {{ p.viewer_ratio.toFixed(1) }}배</template>
            </span>
          </div>
          <div class="pair" :class="{ single: !(showViewers(g) && showPlayers(g)) }">
            <LineChart v-if="showViewers(g)" label="방송 시청자" :points="pick(g, 'viewers')" />
            <LineChart v-if="showPlayers(g)" label="스팀 동시 접속자" :points="pick(g, 'players')" />
          </div>
          <RouterLink class="btn2 sm" :to="`/games/${g.app_id}`">게임 자세히 보기 →</RouterLink>
          <h3>이 게임 방송</h3>
          <StreamList :app-id="g.app_id" :platform="platform" :limit="3" />
        </div>
      </li>
    </ol>
  </section>

</template>
