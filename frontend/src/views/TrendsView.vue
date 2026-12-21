<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { BASELINE, clock, num, useLive, won } from '../api'
import LineChart from '../components/LineChart.vue'
import GameImg from '../components/GameImg.vue'
import PageHead from '../components/PageHead.vue'
import StreamList from '../components/StreamList.vue'
import TrendBadge from '../components/TrendBadge.vue'

const WINDOWS = { '1h': '1시간', '7d': '7일', '30d': '30일' }
const PLATFORMS = { all: '전체', twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
// 탭 둘: 랭킹 (시청자·동접 많은 순, 할인·멀티 거르기) / 급상승 (평소보다 크게 오른 순). 처음엔 전체 랭킹이 먼저
const TABS = { ranking: '랭킹', trend: '급상승' }
const RANK_BY = { viewers: '시청자 많은 순', players: '동접 많은 순' }
const tab = ref('ranking')
const rankBy = ref('viewers')
const span = ref('1h')
const platform = ref('all')
const onSaleOn = ref(false)
const multiOn = ref(false)
const sort = computed(() => (tab.value === 'trend' ? 'trend' : rankBy.value))
// 거르기는 랭킹 탭에서만
const onSale = computed(() => tab.value === 'ranking' && onSaleOn.value)
const multi = computed(() => tab.value === 'ranking' && multiOn.value)
// 동접 순은 플랫폼별 값이 없다 (API가 platform=all만 받음)
watch(sort, (s) => s === 'players' && (platform.value = 'all'))
const open = ref(Number(useRoute().query.game) || null)

const { data, error, load } = useLive(() => `/api/v1/trends?window=${span.value}&platform=${platform.value}&limit=10&sort=${sort.value}&on_sale=${onSale.value}&multi=${multi.value}`)
const { data: genres, error: genreError } = useLive(() => '/api/v1/trends/genres')

// 처음엔 1위를 펼쳐 둔다. 홈에서 골라 왔으면 그 게임
const stop = watch(data, (d) => {
  if (!d?.data.length) return
  if (!d.data.some((g) => g.app_id === open.value)) open.value = d.data[0].app_id
  stop()
})
const pick = (g, key) => g.series.map((p) => ({ at: p.at, value: p[key] }))
// 줄마다 오른쪽 큰 숫자: 보기에 따라 배율 · 시청자 · 동접
const big = (g) => sort.value === 'players' ? [num(g.trend.players_now), '동접']
  : sort.value === 'viewers' ? [num(g.trend.viewers_now), '시청자']
  : [g.trend.viewer_ratio == null ? '-' : `${g.trend.viewer_ratio.toFixed(1)}배`, '평소 대비']
const day = (d) => `${+d.slice(5, 7)}월 ${+d.slice(8, 10)}일`
</script>

<template>
  <PageHead label="랭킹" tone="coin" title="지금 많이 보고 많이 하는 게임.">방송 시청자와 스팀 접속자로 게임 순위를 보여 드려요. 1분마다 새로 고쳐요.</PageHead>

  <div class="page-tabs" role="tablist" aria-label="보기">
    <button v-for="(name, k) in TABS" :key="k" role="tab" :aria-selected="tab === k" @click="tab = k">{{ name }}</button>
  </div>

  <!-- 왼쪽: 랭킹 기준 · 오른쪽: 기간·플랫폼 드롭다운과 (랭킹이면) 거르기 체크 -->
  <div class="rk-bar">
    <div v-if="tab === 'ranking'" class="tabs" role="group" aria-label="랭킹 기준">
      <button v-for="(name, k) in RANK_BY" :key="k" :aria-pressed="rankBy === k" @click="rankBy = k">{{ name }}</button>
    </div>
    <p v-else class="sub rk-note">방송 시청자가 평소보다 크게 늘어난 게임이에요.</p>
    <div class="rk-opts">
      <label class="rk-pick"><span>기간</span>
        <select v-model="span"><option v-for="(name, k) in WINDOWS" :key="k" :value="k">{{ name }}</option></select>
      </label>
      <label class="rk-pick" :title="sort === 'players' ? '동접 순은 전체만 볼 수 있어요' : null"><span>플랫폼</span>
        <select v-model="platform" :disabled="sort === 'players'"><option v-for="(name, k) in PLATFORMS" :key="k" :value="k">{{ name }}</option></select>
      </label>
      <template v-if="tab === 'ranking'">
        <button class="rk-check" :aria-pressed="onSaleOn" @click="onSaleOn = !onSaleOn">할인 중만</button>
        <button class="rk-check" :aria-pressed="multiOn" @click="multiOn = !multiOn">멀티만</button>
      </template>
    </div>
  </div>

  <section>
    <h3><i class="ld" />{{ tab === 'trend' ? '방송 급상승' : RANK_BY[rankBy] }}</h3>
    <p v-if="data" class="recent">
      배율은 {{ BASELINE[data.meta.baseline] || '평소' }} 대비예요.
      <template v-if="span !== '1h' && data.meta.coverage_from">{{ day(data.meta.coverage_from) }}부터 모았어요.&nbsp;</template>
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
      <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
    </p>
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">조건에 맞는 게임이 없어요.</p>
    <ol v-if="data" class="ranks">
      <li v-for="g in data.data" :key="g.app_id">
        <button class="rank" :aria-expanded="open === g.app_id" @click="open = open === g.app_id ? null : g.app_id">
          <span class="no">{{ g.rank }}</span>
          <span class="rimg"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></span>
          <span class="who">
            <span class="line"><b>{{ g.name || '이름 확인 중' }}</b> <TrendBadge :trend="g.trend" />
              <span v-if="g.discount_pct > 0" class="rsale"><b>-{{ Math.round(g.discount_pct * 100) }}%</b> {{ won(g.price_krw) }}</span></span>
            <small>시청자 <span class="num">{{ num(g.trend.viewers_now) }}</span> · 동접 <span class="num">{{ num(g.trend.players_now) }}</span></small>
          </span>
          <span class="big"><b class="num">{{ big(g)[0] }}</b><small>{{ big(g)[1] }}</small></span>
          <LineChart mini :points="pick(g, sort === 'players' ? 'players' : 'viewers')" />
        </button>
        <div v-if="open === g.app_id" class="detail">
          <div class="plats">
            <span v-for="p in g.platforms" :key="p.platform" class="chip">
              {{ PLATFORMS[p.platform] }} <b>{{ num(p.viewers_now) }}</b><template v-if="p.viewer_ratio != null"> · {{ p.viewer_ratio.toFixed(1) }}배</template>
            </span>
          </div>
          <div class="pair">
            <LineChart label="방송 시청자" :points="pick(g, 'viewers')" />
            <LineChart label="스팀 동시 접속자" :points="pick(g, 'players')" />
          </div>
          <RouterLink class="btn2 sm" :to="`/games/${g.app_id}`">게임 자세히 보기 →</RouterLink>
          <h3>이 게임 방송</h3>
          <StreamList :app-id="g.app_id" :platform="platform" :limit="3" />
        </div>
      </li>
    </ol>
  </section>

  <section>
    <h3>지금 방송</h3>
    <StreamList :platform="platform" />
  </section>

  <section>
    <h3>장르별 스팀 접속자</h3>
    <p class="recent">게임 하나가 여러 장르에 들어가서 비율을 더하면 100%를 넘어요.</p>
    <p v-if="genreError && !genres" class="error" role="alert">{{ genreError }}</p>
    <ul v-if="genres" class="bars">
      <li v-for="g in genres.data" :key="g.genre">
        <span>{{ g.genre }}</span>
        <span class="track"><i :style="{ width: `${(g.players_now / genres.data[0].players_now) * 100}%` }" /></span>
        <span class="val">{{ num(g.players_now) }}명 · {{ Math.round(g.share * 100) }}%</span>
      </li>
    </ul>
  </section>
</template>
