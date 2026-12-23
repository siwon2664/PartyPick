<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { CHAT_LEVELS, chatLevel, clock, get, headerImg, heroImg, maxPlayers, num, PLATFORM_NAMES, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import GameMedia from '../components/GameMedia.vue'
import LineChart from '../components/LineChart.vue'
import RollText from '../components/RollText.vue'
import StreamList from '../components/StreamList.vue'
import TrendBadge from '../components/TrendBadge.vue'

// 게임 상세 (12/22 새 디자인): 배너 뒤에서 트레일러가 소리 없이 돌고, 그 위에 이름·설명·가격.
// 아래로 실시간 숫자 4칸 → 스크린샷 + 게임 정보 (같은 높이) → 추이 그래프 → 가격·할인 기록 → 지금 방송
const route = useRoute()
const id = computed(() => Number(route.params.id))
const { data, error, load } = useLive(() => `/api/v1/games/${id.value}`)
const d = computed(() => data.value?.data)
const g = computed(() => d.value?.game)

// ── 배너 트레일러: 스팀 트레일러는 HLS만 있어 사파리는 그대로, 크롬 등은 hls.js로 튼다.
// '동작 줄이기'면 저절로 틀지 않고 그림만 둔다. 영상이 깨지면 그림으로 돌아간다
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
const movies = computed(() => (d.value?.media?.movies || []).filter((m) => m.hls))
const movieAt = ref(0)
const video = ref(null)
const playing = ref(false)
const muted = ref(true)
const progress = ref(0)
const failed = ref(false)
const wantVideo = computed(() => !still && !failed.value && movies.value.length > 0)
let hls = null
async function attach() {
  hls?.destroy()
  hls = null
  const v = video.value
  const m = movies.value[movieAt.value]
  if (!v || !m) return
  if (v.canPlayType('application/vnd.apple.mpegurl')) v.src = m.hls
  else {
    const { default: Hls } = await import('hls.js/light')
    if (!Hls.isSupported() || video.value !== v) return (failed.value = true)
    hls = new Hls()
    hls.on(Hls.Events.ERROR, (_, e) => e.fatal && (failed.value = true))
    hls.loadSource(m.hls)
    hls.attachMedia(v)
  }
  v.muted = muted.value
  v.play().catch(() => (playing.value = false))
}
watch([video, movieAt], attach)
onBeforeUnmount(() => hls?.destroy())
watch(id, () => { movieAt.value = 0; failed.value = false; progress.value = 0 })
const toggle = () => (video.value?.paused ? video.value.play() : video.value?.pause())
const toggleSound = () => { muted.value = !muted.value; if (video.value) video.value.muted = muted.value }
const onTime = () => { const v = video.value; if (v?.duration) progress.value = v.currentTime / v.duration }
function replay(i) {
  window.scrollTo({ top: 0, behavior: still ? 'auto' : 'smooth' })
  failed.value = false
  if (movieAt.value === i && video.value) { video.value.currentTime = 0; video.value.play() } else movieAt.value = i
}
function bigTrailer() {
  const v = video.value
  if (!v) return
  muted.value = v.muted = false
  v.currentTime = 0
  v.play()
  v.requestFullscreen?.()
}
const streams = ref(null)
const toStreams = () => nextTick(() => streams.value?.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' }))
const descOpen = ref(false)

// ── 추이 ──
const SPANS = { '1h': '1시간', '1d': '1일', '7d': '7일' }   // 30일은 뺌 (12/22, 발표까지 모은 기간이 5일 남짓)
const span = ref('7d')
const series = computed(() => {
  const s = d.value?.series
  if (!s) return []
  // 1일은 5분 칸, 7일은 20분 평균 (모은 기록 그대로에 가깝게). 없으면 7일은 예전처럼 하루 칸
  if (span.value === '1h') return s['1h']
  return s[`${span.value}_fine`] ?? (span.value === '7d' ? s['30d'].slice(-7) : [])
})
const pick = (key) => series.value.map((p) => ({ at: p.at, value: p[key] }))
const pricePoints = computed(() => (d.value?.prices || []).map((p) => ({ at: p.at, value: p.price_krw })))
const chatLv = computed(() => chatLevel(d.value?.live?.chat_per_min))

const pct = (v) => `${Math.round(v * 100)}%`
// 지금 할인 중이면 끝나는 날까지 남은 기간 (D-3, 오늘 끝). 게임 정보의 discount_end_at, 없으면 가장 최근 할인 시작 기록의 끝나는 날
const saleEnd = computed(() => {
  const end = g.value?.discount_pct && (g.value.discount_end_at || d.value?.sales?.[0]?.discount_end_at)
  if (!end) return null
  const days = Math.ceil((new Date(end) - Date.now()) / 86400000)
  if (days < 0) return null
  return { text: days === 0 ? '오늘 끝' : `D-${days}`, until: end }
})
// 할인 전 가격: 스팀 값 (initial_krw)이 있으면 그것, 없으면 할인가와 할인율로 거꾸로 구한다 (100원 단위)
const initial = computed(() => {
  const x = g.value
  if (!x?.discount_pct) return null
  if (x.initial_krw) return x.initial_krw
  return x.price_krw ? Math.round(x.price_krw / (1 - x.discount_pct) / 100) * 100 : null
})
const date = (iso) => (iso ? `${+iso.slice(5, 7)}/${+iso.slice(8, 10)}` : '-')
const longDate = (s) => (/^\d{4}-\d{2}-\d{2}/.test(s || '') ? `${s.slice(0, 4)}년 ${+s.slice(5, 7)}월 ${+s.slice(8, 10)}일 출시` : s ? `${s} 출시` : '')
const lowest = computed(() => {
  const ps = (d.value?.prices || []).filter((p) => p.price_krw != null)
  return ps.length ? ps.reduce((a, b) => (b.price_krw < a.price_krw ? b : a)) : null
})
const priceList = computed(() => (d.value?.prices || []).filter((p) => p.price_krw != null))
const priceChanged = computed(() => new Set(priceList.value.map((p) => p.price_krw)).size > 1)   // 12/19부터 값이 한 번이라도 바뀌었나
const days = computed(() => priceList.value.length)
const firstDay = computed(() => date(priceList.value[0]?.at))
const lowestNow = computed(() => lowest.value && g.value?.price_krw != null && g.value.price_krw <= lowest.value.price_krw)
const players = (x) => (x.max_players ? maxPlayers(x.max_players) : x.online_coop || x.online_pvp || x.local_multi ? '여럿이' : '혼자')
const modes = (x) => [x.online_coop && '온라인 협동', x.online_pvp && '온라인 PvP', x.local_multi && '로컬 멀티'].filter(Boolean).join(' · ') || '-'
const store = computed(() => `https://store.steampowered.com/app/${id.value}`)
// 비슷한 게임: 추천 점수 재료로 고른다 (GET /api/recommend/similar). 실패하면 칸을 숨긴다
const similar = ref([])
watch(id, async (now) => {
  similar.value = []
  if (!now) return
  const { games } = await get(`/api/recommend/similar/${now}/`).catch(() => ({ games: [] }))
  if (id.value === now) similar.value = games
}, { immediate: true })
// "이런 게임으로 파티 추천": 이 게임의 대표 태그 두 개를 조건으로 넣고 추천 화면을 연다
const partyTags = computed(() => (g.value?.tags || []).filter((t) => !['무료 플레이', '싱글 플레이어', '멀티플레이어'].includes(t)).slice(0, 2).join(', '))
const OS = { windows: 'Windows', mac: 'macOS', linux: 'Linux' }
const PCOLOR = { twitch: '#9146FF', chzzk: '#00C389', soop: '#2F6BFF' }
const plats = computed(() => (d.value?.live?.platforms || []).filter((p) => p.viewers_now))
const platSum = computed(() => plats.value.reduce((a, p) => a + p.viewers_now, 0) || 1)
const TAGS_SHOWN = 8
const streamLimit = ref(4)
</script>

<template>
  <p v-if="error && !data" class="status-box error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
  <p v-else-if="!g" class="status-box">게임 정보를 불러오는 중…</p>

  <article v-else class="gv">
    <section class="phero gv-hero">
      <div class="phero-bg">
        <video v-if="wantVideo" ref="video" :key="movies[movieAt].hls" :poster="movies[movieAt].thumbnail" muted autoplay loop playsinline
          :aria-label="`${g.name} 트레일러`" @play="playing = true" @pause="playing = false" @timeupdate="onTime" @error="failed = true" />
        <img v-else-if="d.media?.screenshots?.length" :src="d.media.screenshots[0].full" alt="" />
        <GameImg v-else :src="heroImg(g)" :name="g.name" :id="g.app_id" :lazy="false" />
      </div>
      <span v-if="wantVideo" class="prog" aria-hidden="true"><s :style="{ width: `${progress * 100}%` }" /></span>

      <div class="phero-in in gv-in">
        <div class="ht">
          <p class="crumb"><RouterLink to="/trends">급상승</RouterLink> › <b>게임 정보</b></p>
          <h1 class="tt">{{ g.name }}</h1>
          <p class="en">{{ g.name_en && g.name_en !== g.name ? `${g.name_en} · ` : '' }}{{ longDate(g.release_date) }}</p>
          <p v-if="g.description" class="hdesc" :class="{ open: descOpen }">{{ g.description }}</p>
          <button v-if="g.description?.length > 140" class="more-desc" @click="descOpen = !descOpen">{{ descOpen ? '접기' : '설명 더 보기' }}</button>
          <p v-if="d.live" class="tb-line"><TrendBadge :trend="d.live.trend" /></p>
          <p class="facts">
            <span>{{ players(g) }}</span>
            <span v-if="modes(g) !== '-'">{{ modes(g) }}</span>
            <span :class="{ ok: g.korean }">{{ g.korean ? '한국어 지원' : '한국어 미지원' }}</span>
            <span v-if="g.positive_ratio != null">평가 {{ pct(g.positive_ratio) }} 좋아요</span>
          </p>
          <p class="hbtns">
            <button v-if="wantVideo" class="btn white" @click="bigTrailer">▶ 트레일러 크게 보기</button>
            <!-- 12/23: 소리·멈춤도 트레일러 버튼 옆으로 모음 (예전엔 오른쪽 위에 따로 떠 있었음) -->
            <template v-if="wantVideo">
              <button class="vb" :aria-pressed="!muted" :aria-label="muted ? '트레일러 소리 켜기' : '트레일러 소리 끄기'" :title="muted ? '소리 켜기' : '소리 끄기'" @click="toggleSound">{{ muted ? '🔇' : '🔊' }}</button>
              <button class="vb" :aria-label="playing ? '트레일러 멈추기' : '트레일러 다시 틀기'" :title="playing ? '멈추기' : '다시 틀기'" @click="toggle">{{ playing ? '❚❚' : '▶' }}</button>
            </template>
          </p>
        </div>
        <div class="buy">
          <p v-if="saleEnd" class="dd">할인 {{ saleEnd.text }} · {{ date(saleEnd.until) }}까지</p>
          <div class="pr">
            <span v-if="g.discount_pct" class="off">-{{ pct(g.discount_pct) }}</span>
            <span><s v-if="initial">{{ won(initial) }}</s><b class="num">{{ won(g.price_krw) }}</b></span>
          </div>
          <a class="btn steam" :href="store" target="_blank" rel="noopener noreferrer">스팀 상점에서 보기</a>
          <RouterLink v-if="partyTags" class="btn ghost like" :to="{ path: '/party', query: { tags: partyTags } }">이런 게임으로 파티 추천</RouterLink>
          <p v-if="lowest && priceChanged" class="low">모은 기간 최저가 <b>{{ won(lowest.price_krw) }}</b>{{ lowestNow ? ' · 지금이 최저가예요' : '' }}</p>
        </div>
      </div>
    </section>

    <div class="in">
      <ul class="stats">
        <li class="go-streams" role="button" tabindex="0" aria-label="방송 시청자, 누르면 지금 방송으로 내려가요"
          @click="toStreams" @keydown.enter.prevent="toStreams" @keydown.space.prevent="toStreams">
          <small>방송 시청자<span class="jump-hint">방송 보기 ↓</span></small>
          <b class="num"><RollText :text="num(d.live?.trend.viewers_now)" /></b>
          <template v-if="plats.length">
            <span class="stk" aria-hidden="true"><i v-for="p in plats" :key="p.platform" :style="{ flex: p.viewers_now / platSum, background: PCOLOR[p.platform] }" /></span>
            <span class="splats"><span v-for="p in plats" :key="p.platform">{{ PLATFORM_NAMES[p.platform] }} <b class="num">{{ num(p.viewers_now) }}</b></span></span>
          </template>
          <p v-else>지금 켜진 방송이 없어요</p>
        </li>
        <li>
          <small>스팀 동접</small>
          <b class="num"><RollText :text="num(d.live?.trend.players_now)" /></b>
          <p v-if="d.live?.trend.player_ratio != null"><span :class="d.live.trend.player_ratio >= 1 ? 'up' : 'down'">평소의 {{ d.live.trend.player_ratio.toFixed(1) }}배</span></p>
        </li>
        <li>
          <small>최근 30일 평가</small>
          <b class="num">{{ d.live?.recent_positive_ratio == null ? '-' : pct(d.live.recent_positive_ratio) }}</b>
          <p>좋아요<template v-if="g.positive_ratio != null"> · 전체 평가 {{ pct(g.positive_ratio) }}</template></p>
        </li>
        <li :title="`분당 채팅 등급: ${CHAT_LEVELS.map((l) => `${l.label} ${l.range}`).reverse().join(' · ')}`">
          <small>분당 채팅</small>
          <span v-if="chatLv" class="lv big-lv" :class="chatLv.cls">{{ chatLv.label }}</span><b v-else class="num">-</b>
          <p>{{ chatLv ? `분당 ${num(d.live.chat_per_min)}개 · Twitch 방송 일부 기준` : '채팅을 세는 방송이 없어요' }}</p>
        </li>
      </ul>
      <p v-if="d.live" class="upd gv-upd"><span class="live-dot" />{{ clock(d.live.updated_at) }} 갱신 · 1분마다 새로 고쳐요</p>
      <p v-else class="upd gv-upd">이 게임은 실시간 값을 모으지 않아요.</p>

      <div class="ggrid">
        <section class="media-sec">
          <div class="gsh"><h2>트레일러와 스크린샷</h2><small>트레일러 {{ d.media?.movies?.length || 0 }}개 · 스크린샷 {{ d.media?.screenshots?.length || 0 }}장</small></div>
          <GameMedia :media="d.media" :game="g" @trailer="replay" />
        </section>
        <aside class="gaside">
          <div class="gcard">
            <h3>게임 정보</h3>
            <dl>
              <dt>출시일</dt><dd>{{ g.release_date || '-' }}</dd>
              <dt>인원</dt><dd>{{ players(g) }}</dd>
              <dt>멀티</dt><dd>{{ modes(g) }}</dd>
              <dt>한국어</dt><dd :class="{ good: g.korean }">{{ g.korean ? '지원' : '미지원' }}</dd>
              <dt>평가</dt><dd>{{ g.positive_ratio == null ? '-' : `${pct(g.positive_ratio)} 좋아요` }} <small>({{ num(g.review_count) }}개)</small>
                <span v-if="g.positive_ratio != null" class="rv"><s :style="{ width: pct(g.positive_ratio) }" /></span></dd>
              <dt>플랫폼</dt><dd>{{ (g.platforms || []).map((p) => OS[p] || p).join(', ') || '-' }}</dd>
            </dl>
          </div>
          <div v-if="g.tags?.length" class="gcard">
            <h3>태그</h3>
            <p class="gtags">
              <span v-for="t in g.tags.slice(0, TAGS_SHOWN)" :key="t">{{ t }}</span>
              <span v-if="g.tags.length > TAGS_SHOWN" class="more2" :title="g.tags.slice(TAGS_SHOWN).join(', ')">+{{ g.tags.length - TAGS_SHOWN }}</span>
            </p>
          </div>
        </aside>
      </div>

      <section class="gsec">
        <div class="gsh">
          <h2>추이</h2>
          <div class="pills boxed sm" role="group" aria-label="기간">
            <button v-for="(name, k) in SPANS" :key="k" :aria-pressed="span === k" @click="span = k">{{ name }}</button>
          </div>
        </div>
        <div class="gcharts">
          <LineChart :points="pick('viewers')" label="방송 시청자" unit="명" />
          <LineChart :points="pick('players')" label="스팀 동접" unit="명" tone="sky" />
        </div>
      </section>

      <section class="gsec">
        <div class="gsh"><h2>가격 · 할인 기록</h2></div>
        <div v-if="!priceChanged && !d.sales.length" class="gsales gflat">
          <p v-if="lowest" class="lo">{{ firstDay }}부터 {{ days }}일 동안 <b>{{ lowest.price_krw ? won(lowest.price_krw) : '무료' }}</b> 그대로예요.</p>
          <p v-if="g.discount_pct" class="sub">지금 -{{ pct(g.discount_pct) }} 할인은 {{ firstDay }} 전에 시작했어요.</p>
        </div>
        <div v-else class="gcharts">
          <LineChart :points="pricePoints" label="날마다 최저가" unit="원" tone="gold" />
          <div class="gsales">
            <p v-if="lowest" class="lo">모은 기간 최저가 <b>{{ won(lowest.price_krw) }}</b> <small>{{ date(lowest.at) }}</small></p>
            <p v-if="!d.sales.length" class="sub">모은 기간에 할인을 시작한 기록이 없어요.</p>
            <ul v-else>
              <li v-for="s in d.sales" :key="s.detected_at">
                <span>{{ date(s.detected_at) }} 할인 시작<small v-if="s.discount_end_at"> · {{ date(s.discount_end_at) }}까지</small></span>
                <span><span class="o">-{{ pct(s.discount_pct) }}</span><span class="p num">{{ won(s.price_krw) }}</span></span>
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section v-if="similar.length" class="gsec">
        <div class="gsh"><h2>비슷한 게임</h2></div>
        <ul class="gsim">
          <li v-for="x in similar" :key="x.app_id"><RouterLink :to="`/games/${x.app_id}`">
            <span class="pic"><GameImg :src="headerImg(x)" :name="x.name" :id="x.app_id" /></span>
            <b class="clip">{{ x.name }}</b>
            <small>{{ x.is_free ? '무료' : won(x.price_krw) }}<template v-if="x.positive_pct != null"> · 평가 {{ x.positive_pct }}%</template></small>
          </RouterLink></li>
        </ul>
      </section>

      <section ref="streams" class="gsec gstreams">
        <div class="gsh"><h2><span class="ld" />지금 방송</h2><small>시청자 많은 순</small></div>
        <StreamList :app-id="g.app_id" :limit="streamLimit" />
        <p v-if="streamLimit < 20" class="more"><button class="btn ghost" @click="streamLimit += 8">방송 더 보기</button></p>
      </section>
    </div>
  </article>
</template>

<style>
.gv-hero { height: 700px; }
.gv-hero .phero-bg video { background: #000; }
/* 12/23: 막을 옅고 좁게 (왼쪽 절반이 막에 가려 영상이 안 보였음). 색은 테마를 따른다 */
.gv-hero::after { background:
  linear-gradient(90deg, rgb(var(--bg-rgb) / .9) 16%, rgb(var(--bg-rgb) / .6) 36%, rgb(var(--bg-rgb) / .2) 56%, transparent 68%),
  linear-gradient(0deg, rgb(var(--bg-rgb)) 4%, transparent 40%),
  linear-gradient(180deg, rgb(var(--bg-rgb) / .85) 2%, rgb(var(--bg-rgb) / .35) 14%, transparent 28%); }
.gv-hero .ht { text-shadow: 0 0 14px rgb(var(--bg-rgb) / .9); }   /* 바탕색 번짐: 영상이 밝아도 글자가 읽히게 */
.gv-hero .ht .btn, .gv-hero .ht .vb, .gv-hero .facts span, .gv-hero .tbadge { text-shadow: none; }
.gv-hero .btn.white { box-shadow: 0 2px 12px rgb(0 0 0 / .18); }   /* 밝은 테마에서 흰 바탕에 묻히지 않게 */
.gv-in { height: 100%; padding-top: 124px; padding-bottom: 0; }
.vb { display: grid; place-items: center; width: 50px; height: 50px; padding: 0; border: 1px solid #ffffff59; border-radius: 50%; background: #0B0A0E66; backdrop-filter: blur(6px); font-size: 17px; font-weight: 500; color: #fff; }
.vb:hover { background: #0B0A0Ecc; }
.prog { position: absolute; z-index: 3; left: 0; right: 0; bottom: 0; height: 3px; background: #ffffff26; }
.prog s { display: block; height: 100%; background: var(--violet2); text-decoration: none; transition: width .25s linear; }
.ht { width: min(620px, 100%); }
.crumb { font-size: 14px; color: var(--soft); }
.crumb a:hover { text-decoration: underline; }
.crumb b { color: var(--ink); font-weight: 500; }
.tt { font: 700 64px/1.1 var(--font); letter-spacing: -.02em; margin: 18px 0 10px; }
.en { font-size: 15px; color: var(--soft); }
.hdesc { margin-top: 16px; font-size: 16.5px; line-height: 1.75; color: var(--soft); display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.hdesc.open { -webkit-line-clamp: unset; }
.more-desc { border: 0; background: none; padding: 2px 0; color: var(--violet-ink); font-weight: 500; font-size: 14px; }
.tb-line { margin-top: 18px; }
.tb-line .tbadge { font-size: 14px; padding: 5px 14px; }
.facts { display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
.facts span { background: var(--chip); border: 1px solid var(--chip); border-radius: 30px; padding: 5px 14px; font-size: 14px; font-weight: 500; }
.facts .ok { color: var(--green-ink); }
.hbtns { display: flex; gap: 10px; margin-top: 28px; flex-wrap: wrap; }
.hbtns .btn { font-size: 16px; padding: 13px 28px; }
.buy { position: absolute; z-index: 2; right: 0; bottom: 64px; width: 340px; text-align: center; }
.buy::before { content: ''; position: absolute; inset: -60px -40px; z-index: -1; background: radial-gradient(closest-side, rgb(var(--bg-rgb) / .9), rgb(var(--bg-rgb) / .6) 55%, transparent); }
.dd { display: inline-block; background: #FF2747cc; color: #fff; border-radius: 8px; padding: 3px 10px; font-size: 13px; font-weight: 500; }
.pr { display: flex; align-items: center; justify-content: center; gap: 14px; margin-top: 12px; }
.pr > span:last-child { display: flex; flex-direction: column; text-align: left; }
.pr .off { background: var(--red); color: #fff; font: 700 26px/1 var(--font); padding: 10px 12px; border-radius: 12px; }
.pr s { color: var(--soft); font-size: 15px; }
.pr b { font: 700 40px/1.1 var(--font); }
.steam { display: flex; margin-top: 18px; width: 100%; font-size: 16px; padding: 11px; box-shadow: 0 6px 20px #0006; }
.buy .like { display: flex; margin-top: 10px; font-size: 15px; padding: 10px; }
.low { margin-top: 10px; font-size: 13px; color: var(--soft); }
.low b { color: var(--gold); font-weight: 500; }

.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-top: 22px; position: relative; z-index: 3; }
.stats li { background: var(--panel); border-radius: 18px; padding: 20px 22px; border: 1px solid var(--chip); min-width: 0; }
.go-streams { cursor: pointer; transition: border-color .15s; }
.go-streams:hover, .go-streams:focus-visible { border-color: var(--violet2); }
.jump-hint { float: right; font-weight: 500; color: var(--violet-ink); }
.stats small { display: block; font-size: 13.5px; font-weight: 500; color: var(--soft); }
.stats li > b { font: 700 34px/1.2 var(--font); display: block; margin-top: 4px; }
.stats p { font-size: 13px; color: var(--muted); margin-top: 4px; }
.stats .up { color: var(--green-ink); font-weight: 500; }
.stats .down { font-weight: 500; }
.big-lv { font: 500 20px/1 var(--font); padding: 8px 16px; margin-top: 6px; }
.stk { display: flex; height: 6px; border-radius: 4px; overflow: hidden; gap: 2px; margin-top: 8px; }
.splats { display: flex; gap: 12px; margin-top: 6px; white-space: nowrap; font-size: 12.5px; color: var(--muted); overflow: hidden; }
.splats b { color: var(--ink); font-weight: 500; }
.gv-upd { margin-top: 10px; }
.ggrid { display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 36px; margin: 40px 0 0; align-items: stretch; }
.gsh { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.gsh h2 { font: 700 26px/1.3 var(--font); letter-spacing: -.02em; display: flex; align-items: center; }
.gsh small { font-size: 13.5px; }
.gm-big { position: relative; border-radius: 20px; overflow: hidden; background: var(--panel); }
.gm-big img, .gm-big .ph { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; }
.gm-cap { position: absolute; left: 18px; bottom: 16px; background: #0B0A0Ecc; color: #fff; border-radius: 8px; padding: 4px 12px; font-size: 13.5px; font-weight: 500; }
.gm-nav { position: absolute; top: 50%; transform: translateY(-50%); width: 44px; height: 44px; border-radius: 50%; border: 0; background: #0B0A0E99; color: #fff; font-size: 26px; line-height: 1; opacity: 0; transition: opacity .2s; }
.gm-big:hover .gm-nav, .gm-nav:focus-visible { opacity: 1; }
.gm-nav.prev { left: 14px; } .gm-nav.next { right: 14px; }
.gm-thumbs { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
.gm-thumbs button { position: relative; display: block; width: 100%; aspect-ratio: 16 / 9; padding: 0; border: 0; border-radius: 10px; overflow: hidden; background: var(--panel2); opacity: .6; }
.gm-thumbs button:hover { opacity: .9; }
.gm-thumbs button[aria-pressed='true'] { opacity: 1; box-shadow: inset 0 0 0 3px var(--violet2); }
.gm-thumbs img { width: 100%; height: 100%; object-fit: cover; }
.gm-thumbs button[aria-pressed='true'] img { outline: 3px solid var(--violet2); outline-offset: -3px; }
.gm-thumbs i { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font-size: 18px; font-style: normal; color: #fff; text-shadow: 0 0 8px #000; }
.gm-none { display: grid; place-items: center; height: 100%; font-size: 11px; color: var(--muted); }
.gm-tip { margin-top: 10px; }
.gaside { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.gcard { background: var(--panel); border-radius: 20px; padding: 20px 24px 18px; }
.gcard h3 { font: 700 18px/1.35 var(--font); margin-bottom: 10px; }
.gcard dl { display: grid; grid-template-columns: 76px 1fr; row-gap: 9px; font-size: 15px; margin: 0; }
.gcard dt { color: var(--faint); }
.gcard dd { margin: 0; font-weight: 500; }
.gcard dd small { font-weight: 300; }
.good { color: var(--green-ink); }
.rv { display: block; margin-top: 6px; height: 8px; border-radius: 5px; background: var(--line); overflow: hidden; }
.rv s { display: block; height: 100%; background: linear-gradient(90deg, var(--green), var(--green-ink)); }
.gtags { display: flex; flex-wrap: wrap; gap: 7px; }
.gtags span { font-size: 13px; background: var(--chip); border-radius: 20px; padding: 4px 12px; color: var(--soft); }
.gtags .more2 { background: none; color: var(--muted); }
.gsec { margin-top: 56px; }
.gcharts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 380px), 1fr)); gap: 20px; }
.gcharts .plot { height: 200px; }
.gnote { font-size: 13.5px; color: var(--muted); margin: -8px 0 14px; }
.gsales { background: var(--panel); border-radius: 18px; padding: 18px 20px; }
.gsales .lo { font-size: 14px; color: var(--soft); }
.gflat { display: flex; flex-direction: column; gap: 6px; }
.gflat .lo b { font-size: 20px; }
.gsales .lo b { font: 700 24px var(--font); color: var(--gold); margin: 0 6px; }
.gsales li { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid var(--line); margin-top: 12px; }
.gsales li > span:last-child { display: flex; gap: 8px; align-items: center; }
.gsales .o { background: var(--red); color: #fff; font-weight: 500; padding: 2px 8px; border-radius: 6px; font-size: 13px; }
.gsales .p { font: 700 18px var(--font); }
.gsim { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 18px 16px; }
.gsim .pic { display: block; border-radius: 12px; overflow: hidden; margin-bottom: 10px; }
.gsim .pic img, .gsim .pic .ph { width: 100%; aspect-ratio: 460 / 215; object-fit: cover; }
.gsim b { display: block; font-size: 15px; font-weight: 500; }
.gsim a:hover b { color: var(--violet3); }
.ld { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--red); margin-right: 12px; box-shadow: 0 0 0 5px #FF274733; }
.gstreams { scroll-margin-top: 24px; }
@media (max-width: 1000px) {
  .gv-hero { height: auto; }
  .gv-in { height: auto; padding-bottom: 40px; }
  .buy { position: relative; bottom: auto; right: auto; margin-top: 36px; text-align: left; }
  .pr { justify-content: flex-start; }
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ggrid { grid-template-columns: minmax(0, 1fr); }
  .gm-thumbs { grid-template-columns: repeat(5, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  .tt { font-size: 40px; }
  .stats { grid-template-columns: minmax(0, 1fr); }
  .buy { width: 100%; }
}
</style>
