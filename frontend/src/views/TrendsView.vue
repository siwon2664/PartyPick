<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { BASELINE, clock, heroImg, num, PLATFORM_NAMES, trendLine, useLive } from '../api'
import GameImg from '../components/GameImg.vue'
import LineChart from '../components/LineChart.vue'
import RankRow from '../components/RankRow.vue'
import RollText from '../components/RollText.vue'
import StreamList from '../components/StreamList.vue'
import TrendBadge from '../components/TrendBadge.vue'

// 급상승 (12/22 새 디자인): 1위는 큰 카드 + 오른쪽 그래프, 2위부터 10위는 줄. 줄을 누르면 그래프와 지금 방송이 펼쳐진다
const WINDOWS = { '1h': '1시간', '1d': '1일', '7d': '7일' }   // 30일은 뺌 (12/22, 발표까지 모은 기간이 5일 남짓)
const PLATFORMS = { all: '전체', ...PLATFORM_NAMES }
const span = ref('7d')   // 그래프 기본은 7일 (12/22). 순위와 배율은 기간과 상관없이 지금 값
const platform = ref('all')
// 처음엔 모두 접어 둔다. 홈에서 게임을 골라 왔을 때만 그 게임을 펼친다 (12/21)
const open = ref(Number(useRoute().query.game) || null)

const { data, error, load } = useLive(() => `/api/v1/trends?window=${span.value}&platform=${platform.value}&limit=10${span.value === '1h' ? '' : '&step=fine'}`)
const top = computed(() => data.value?.data[0])
const rest = computed(() => data.value?.data.slice(1) || [])
// 배너 그림은 1위 카드와 겹치지 않게 2위 (없으면 1위)
const banner = computed(() => data.value?.data[1] ?? top.value)

// 펼친 그래프: 방송 급상승은 시청자만, 동접 급상승은 동접만, 둘 다 뜨는 중이거나 그 밖은 둘 다
const showViewers = (g) => g.trend.status !== 'players'
const showPlayers = (g) => g.trend.status !== 'stream'
const toggle = (g) => (open.value = open.value === g.app_id ? null : g.app_id)
const pick = (g, key) => g.series.map((p) => ({ at: p.at, value: p[key] }))
const day = (d) => `${+d.slice(5, 7)}월 ${+d.slice(8, 10)}일`
const share = (t) => (t.top_channel_share == null ? null : Math.round(t.top_channel_share * 100))
const maxRise = computed(() => Math.max(...rest.value.map((g) => g.trend.rise_ratio ?? 0), 1))
</script>

<template>
  <section class="phero sub-hero">
    <div class="phero-bg"><GameImg v-if="banner" :key="banner.app_id" :src="heroImg(banner)" :name="banner.name" :id="banner.app_id" :lazy="false" /></div>
    <div class="phero-in in">
      <p class="kick">급상승</p>
      <h1>지금 뜨는 게임을 봐요.</h1>
      <p class="lede">방송 시청자와 스팀 접속자로 지금 뜨는 게임을 보여 드려요. 1분마다 새로 고쳐요.</p>
    </div>
  </section>

  <div class="in trends">
    <div class="toolbar">
      <div class="pills boxed">
        <span class="sr-only">기간</span>
        <button v-for="(name, k) in WINDOWS" :key="k" :aria-pressed="span === k" @click="span = k">{{ name }}</button>
        <hr />
        <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}</button>
      </div>
      <p v-if="data" class="upd">
        <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
        <template v-else><span class="live-dot" /><b>{{ clock(data.meta.updated_at) }}</b> 갱신</template>
        · 배율은 {{ BASELINE[data.meta.baseline] || '평소' }} 대비<br />
        <template v-if="span !== '1h' && data.meta.coverage_from">{{ day(data.meta.coverage_from) }}부터 모았고, 그래프는 {{ span === '1d' ? '5분마다 모은 값' : '20분 평균' }}이에요</template>
      </p>
    </div>

    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="status-box">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="status-box">지금은 크게 뜨는 게임이 없어요.</p>

    <div v-if="top" class="fwrap">
      <article class="tfeat">
        <GameImg :src="heroImg(top)" :name="top.name" :id="top.app_id" :lazy="false" />
        <div class="fi">
          <p class="rk"><em>1위</em><TrendBadge :trend="top.trend" /><span v-if="top.discount_pct > 0" class="sale-tag">-{{ Math.round(top.discount_pct * 100) }}%</span></p>
          <h2><RouterLink :to="`/games/${top.app_id}`">{{ top.name || '이름 확인 중' }}</RouterLink></h2>
          <p class="ln">{{ trendLine(top.trend) }}<template v-if="showViewers(top) && share(top.trend) != null"> ·
            <span class="share" :class="{ hi: share(top.trend) >= 50 }">1위 방송 쏠림 {{ share(top.trend) }}%</span></template></p>
          <p v-if="top.tags?.length" class="tg"><i v-for="t in top.tags" :key="t">{{ t }}</i></p>
          <p v-if="showViewers(top)" class="pcs">
            <span v-for="p in top.platforms.filter((p) => p.viewers_now)" :key="p.platform" class="pc">
              {{ PLATFORMS[p.platform] }} <b class="num"><RollText :text="num(p.viewers_now)" /></b><template v-if="p.viewer_ratio != null"> · {{ p.viewer_ratio.toFixed(1) }}배</template>
            </span>
          </p>
        </div>
      </article>
      <aside class="fchart">
        <LineChart v-if="showViewers(top)" :label="`방송 시청자 · ${WINDOWS[span]}`" :points="pick(top, 'viewers')" unit="명" />
        <LineChart v-else :label="`스팀 동시 접속자 · ${WINDOWS[span]}`" :points="pick(top, 'players')" unit="명" tone="sky" />
        <p class="fbtn">
          <RouterLink class="btn" :to="`/games/${top.app_id}`">게임 자세히 보기</RouterLink>
          <RouterLink class="btn ghost" :to="`/live?game=${top.app_id}`">이 게임 방송 보기</RouterLink>
        </p>
      </aside>
    </div>

    <section v-if="rest.length" class="sec">
      <div class="shead"><h2>2위부터 {{ rest.length + 1 }}위</h2><small>줄을 누르면 그래프와 지금 방송이 펼쳐져요</small></div>
      <div class="rank t-row rank-head" aria-hidden="true">
        <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">상승 폭 (1위 대비)</span><span class="big">어제 대비 동접</span><span class="cv" />
      </div>
      <ol class="ranks">
        <li v-for="g in rest" :key="g.app_id" :class="{ open: open === g.app_id }">
          <!-- 안에 게임 이름 링크가 있어 button 대신 role=button (방송 화면과 같음) -->
          <div class="rank t-row" role="button" tabindex="0" :aria-expanded="open === g.app_id"
            @click="toggle(g)" @keydown.enter.self.prevent="toggle(g)" @keydown.space.self.prevent="toggle(g)">
            <RankRow :g="g" :name-to="`/games/${g.app_id}`" :bar="(g.trend.rise_ratio ?? 0) / maxRise">
              <template #badge><TrendBadge :trend="g.trend" /></template>
              <!-- 1위 방송 쏠림: 시청자 중 1위 방송 하나가 차지하는 몫. 크면 스트리머 한 명 덕분 -->
              <small v-if="trendLine(g.trend)">{{ trendLine(g.trend) }}<template v-if="showViewers(g) && share(g.trend) != null"> ·
                <span class="share" :class="{ hi: share(g.trend) >= 50 }">1위 방송 쏠림 {{ share(g.trend) }}%{{ share(g.trend) >= 50 ? ' (한 방송이 대부분)' : '' }}</span></template></small>
            </RankRow>
            <span class="cv" aria-hidden="true">{{ open === g.app_id ? '▴' : '▾' }}</span>
          </div>
          <div v-if="open === g.app_id" class="det">
            <p v-if="showViewers(g)" class="pcs">
              <span v-for="p in g.platforms.filter((p) => p.viewers_now)" :key="p.platform" class="pc">
                {{ PLATFORMS[p.platform] }} <b class="num"><RollText :text="num(p.viewers_now)" /></b><template v-if="p.viewer_ratio != null"> · {{ p.viewer_ratio.toFixed(1) }}배</template>
              </span>
            </p>
            <div class="pair">
              <LineChart v-if="showViewers(g)" label="방송 시청자" :points="pick(g, 'viewers')" unit="명" />
              <LineChart v-if="showPlayers(g)" label="스팀 동시 접속자" :points="pick(g, 'players')" unit="명" tone="sky" />
            </div>
            <h3>이 게임 방송</h3>
            <StreamList class="three" :app-id="g.app_id" :platform="platform" :limit="3" />
          </div>
        </li>
      </ol>
    </section>
    <p class="rule">방송 급상승: 시청자가 평소의 1.5배 이상 (1위 방송 하나를 빼고 셈) · 동접 급상승: 스팀 동접이 평소나 어제 이 시간의 1.2배 이상 · 뜨는 중: 둘 다<br />
      1위 방송 쏠림은 시청자 중 가장 큰 방송 하나가 차지하는 몫이에요. 50%를 넘으면 스트리머 한 명 덕분일 수 있어요.</p>
  </div>
</template>

<style>
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.trends .toolbar { margin-top: 6px; }
.fwrap { display: grid; grid-template-columns: minmax(0, 1fr) 400px; gap: 16px; margin-top: 30px; }
.tfeat { position: relative; min-height: 440px; border-radius: 22px; overflow: hidden; background: var(--panel); }
.tfeat > img, .tfeat > .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: 100% 40%; aspect-ratio: auto; }
.tfeat::after { content: ''; position: absolute; inset: 0; background: linear-gradient(90deg, rgb(var(--bg-rgb) / .95) 0%, rgb(var(--bg-rgb) / .88) 40%, transparent 72%), linear-gradient(0deg, rgb(var(--bg-rgb) / .8), transparent 42%); }
.fi { position: absolute; z-index: 2; left: 40px; top: 36px; bottom: 38px; width: min(520px, 100% - 80px); display: flex; flex-direction: column; }
.fi .rk { display: flex; gap: 10px; align-items: center; }
.fi .rk em { font-style: normal; background: var(--violet); color: #fff; font: 700 19px/1 var(--font); padding: 9px 16px; border-radius: 30px; }
.fi h2 { font: 700 50px/1.15 var(--font); margin: auto 0 12px; letter-spacing: -.02em; }
.fi h2 a:hover { text-decoration: underline; text-underline-offset: 5px; }
.fi .ln { font-size: 16.5px; color: var(--soft); }
.share.hi { color: var(--gold); }
.fi .tg, .trends .tg { display: flex; gap: 6px; flex-wrap: wrap; margin: 14px 0 20px; }
.trends .tg i { font-style: normal; font-size: 12.5px; background: var(--chip); border-radius: 20px; padding: 2px 11px; color: var(--soft); }
.pcs { display: flex; gap: 8px; flex-wrap: wrap; }
.pc { font-size: 14px; background: var(--chip); border-radius: 30px; padding: 5px 14px; color: var(--soft); }
.pc b { color: var(--ink); font-weight: 500; }
.fchart { background: var(--panel); border-radius: 22px; padding: 8px 4px 24px; display: flex; flex-direction: column; min-width: 0; }
.fchart .chart { flex: 1; background: none; }
.fchart .plot { height: auto; flex: 1; min-height: 200px; }
.fchart .plot svg { position: absolute; inset: 0; }   /* 그래프가 제 비율대로 칸을 밀어 늘리지 않고, 왼쪽 칸 높이에 맞춰 남는 자리만 쓴다 */
.fbtn { display: flex; gap: 8px; margin: 0 20px; }
.fbtn .btn { flex: 1; font-size: 15px; padding: 12px 10px; }
.trends .shead { align-items: baseline; margin-bottom: 18px; }
.trends .shead small { font-size: 14px; }
.rank.t-row { grid-template-columns: 54px 172px minmax(0, 1fr) minmax(120px, 300px) 150px 24px; grid-template-areas: 'no img who bar big cv'; gap: 22px; padding: 16px 24px; border-radius: 16px; }
.rank.t-row .rimg { width: 172px; border-radius: 10px; }
.rank.t-row .no { font-size: 30px; }
.rank.t-row .who b { font-size: 19px; }
.rank.t-row .rbar { height: 10px; }
.rank.t-row .big .vs { font-size: 17px; }
.rank.t-row .cv { grid-area: cv; color: var(--muted); font-size: 18px; }
.rank.t-row.rank-head { padding: 0 24px 10px; }
.rank.t-row.rank-head .no { font: 300 13px var(--font); color: var(--muted); }
.rank.t-row.rank-head .rbar, .rank.t-row.rank-head .rimg { height: auto; overflow: visible; background: none; }
.trends .ranks > li { border-radius: 16px; }
.trends .ranks > li.open { background: var(--panel2); box-shadow: inset 0 0 0 1px #9A55FF66; }
.trends .ranks > li.open .rank { background: none; border-color: transparent; }
.det { padding: 0 24px 24px 100px; }
.det .pcs { margin-bottom: 16px; }
.det .pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }
.det .pair .chart { background: var(--bg); }
.det h3 { font: 700 17px/1 var(--font); margin: 22px 0 12px; }
.streams.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.trends .rule { margin-top: 20px; font-size: 13.5px; color: var(--muted); line-height: 1.7; }
@media (max-width: 1000px) {
  .fwrap { grid-template-columns: minmax(0, 1fr); }
  .rank.t-row { grid-template-columns: 36px 96px minmax(0, 1fr) 110px 20px; grid-template-areas: 'no img who big cv' 'no img bar bar cv'; }
  .rank.t-row .rimg { width: 96px; }
  .det { padding-left: 24px; }
}
@media (max-width: 720px) {
  .fi h2 { font-size: 34px; }
  .rank.t-row { grid-template-columns: 28px minmax(0, 1fr) 96px 16px; grid-template-areas: 'no who big cv' 'no bar bar cv'; padding: 12px; }
  .streams.three { grid-template-columns: minmax(0, 1fr); }
}
</style>
