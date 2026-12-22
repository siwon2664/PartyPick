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

// 12/22 시험: 최근 하루 안에 할인을 시작한 게임 (홈과 같은 값)
const { data: home } = useLive(() => '/api/v1/home')
const { data, error, load } = useLive(() => `/api/v1/trends?window=${span.value}&platform=${platform.value}&limit=10${span.value === '1h' ? '' : '&step=fine'}`)

// 펼친 그래프: 방송 급상승은 시청자만, 동접 급상승은 동접만, 둘 다 뜨는 중이거나 그 밖은 둘 다
const showViewers = (g) => g.trend.status !== 'players'
const showPlayers = (g) => g.trend.status !== 'stream'
const both = (g) => showViewers(g) && showPlayers(g)
const toggle = (g) => (open.value = open.value === g.app_id ? null : g.app_id)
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

  <p v-if="home?.data.sales.length" class="sale-strip">
    <b>방금 할인 시작</b>
    <RouterLink v-for="s in home.data.sales.slice(0, 5)" :key="s.app_id" :to="`/games/${s.app_id}`">{{ s.name || '이름 확인 중' }} <span class="sale-tag">-{{ Math.round(s.discount_pct * 100) }}%</span></RouterLink>
  </p>

  <section>
    <p v-if="data" class="recent">
      배율은 {{ BASELINE[data.meta.baseline] || '평소' }} 대비예요.
      <template v-if="span !== '1h' && data.meta.coverage_from">{{ day(data.meta.coverage_from) }}부터 모았고, 그래프는 {{ span === '7d' ? '20분' : '1시간' }} 평균이에요.&nbsp;</template>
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
        <!-- 안에 게임 이름 링크가 있어 button 대신 role=button (방송 탭과 같음) -->
        <div class="rank row5" role="button" tabindex="0" :aria-expanded="open === g.app_id"
          @click="toggle(g)" @keydown.enter.self.prevent="toggle(g)" @keydown.space.self.prevent="toggle(g)">
          <RankRow :g="g" :name-to="`/games/${g.app_id}`" :bar="g.trend.rise_ratio / (data.data[0].trend.rise_ratio || 1)">
            <template #badge><TrendBadge :trend="g.trend" /></template>
            <!-- 12/22 시험: 시청자·방송 줄 오른쪽에 1위 방송 쏠림 (시청자 중 1위 방송 하나가 차지하는 몫. 크면 스트리머 한 명 덕분) -->
            <small v-if="trendLine(g.trend)">{{ trendLine(g.trend) }}<template v-if="showViewers(g) && g.trend.top_channel_share != null"> ·
              <span class="share" :class="{ hi: g.trend.top_channel_share >= 0.5 }">1위 방송 쏠림 {{ Math.round(g.trend.top_channel_share * 100) }}%{{ g.trend.top_channel_share >= 0.5 ? ' (한 방송이 대부분)' : '' }}</span></template></small>
          </RankRow>
        </div>
        <div v-if="open === g.app_id" class="detail">
          <div v-if="showViewers(g)" class="plats">
            <span v-for="p in g.platforms" :key="p.platform" class="chip">
              {{ PLATFORMS[p.platform] }} <b>{{ num(p.viewers_now) }}</b><template v-if="p.viewer_ratio != null"> · {{ p.viewer_ratio.toFixed(1) }}배</template>
            </span>
          </div>
          <!-- 둘 다 뜨는 중이면 그래프 둘을 한 줄에, 방송은 아래. 하나만 뜨면 그 그래프와 방송을 한 줄에 반반 -->
          <div v-if="both(g)" class="pair">
            <LineChart label="방송 시청자" :points="pick(g, 'viewers')" />
            <LineChart label="스팀 동시 접속자" :points="pick(g, 'players')" />
          </div>
          <div class="pair" :class="{ single: both(g) }">
            <template v-if="!both(g)">
              <LineChart v-if="showViewers(g)" label="방송 시청자" :points="pick(g, 'viewers')" />
              <LineChart v-else label="스팀 동시 접속자" :points="pick(g, 'players')" />
            </template>
            <div class="streams-col">
              <h3>이 게임 방송</h3>
              <StreamList :app-id="g.app_id" :platform="platform" :limit="3" />
            </div>
          </div>
        </div>
      </li>
    </ol>
  </section>

</template>
