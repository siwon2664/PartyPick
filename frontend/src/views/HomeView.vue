<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { BASELINE, CHAT_LEVELS, chatLevel, clock, headerImg, heroImg, num, posterImg, short, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import Icon from '../components/Icon.vue'
import MyParties from '../components/MyParties.vue'
import RollText from '../components/RollText.vue'
import { useRouter } from 'vue-router'
import { account } from '../account'
import { invited, parties, starter } from '../parties'

// 홈 (12/22 새 디자인): 큰 배너 (지금 뜨는 게임 1~3위를 돌아가며) → 순위 포스터 줄 → 채팅이 가장 뜨거운 게임 → 방금 할인 시작 → 보라 띠 (많이 고른 게임)
const { data, error, load } = useLive(() => '/api/v1/home')
const { data: totals } = useLive(() => '/api/v1/trends/genres')   // 지금 스팀 접속자 합과 방송 시청자 합

// ── 배너: 1~3위를 7초마다 넘긴다 (점을 누르면 그 게임, '동작 줄이기'면 넘기지 않음) ──
const slides = computed(() => (data.value?.data.trending || []).slice(0, 3))
const at = ref(0)
const cur = computed(() => slides.value[at.value] ?? slides.value[0])
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
let timer
const restart = () => {
  clearInterval(timer)
  if (!still) timer = setInterval(() => slides.value.length > 1 && (at.value = (at.value + 1) % slides.value.length), 7000)
}
onMounted(restart)
onBeforeUnmount(() => clearInterval(timer))
const go = (i) => { at.value = i; restart() }
const ratioOf = (t) => t?.rise_ratio ?? t?.viewer_ratio
const why = (g) => {
  const t = g.trend
  const r = ratioOf(t)
  if (r == null) return t.viewers_now ? `시청자 ${num(t.viewers_now)}명` : `동접 ${num(t.players_now)}명`
  const what = t.status === 'players' ? '동접' : '시청자'
  return `${what} ${t.rise_basis === 'yesterday' ? '어제 이 시간의' : '평소의'} ${r.toFixed(1)}배`
}

// ── 순위 포스터 줄: 세 가지 보기 × 플랫폼 × 할인·여럿이 ──
const VIEWS = { trend: ['지금 뜨는 게임', 'up'], viewers: ['많이 보는 게임', 'cam'], players: ['많이 하는 게임', 'man'] }
const PLATFORMS = { all: '전체', twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const view = ref('trend')
const platform = ref('all')
const onSale = ref(false)
const multi = ref(false)
watch(view, (v) => v === 'players' && (platform.value = 'all'))   // 동접은 플랫폼 구분이 없다
const { data: row } = useLive(() => `/api/v1/trends?window=1h&sort=${view.value}&platform=${platform.value}&limit=12&on_sale=${onSale.value}&multi=${multi.value}`)
// 10초마다 1위부터 차례로 이름이 넘어간다 (실시간 검색어처럼). 순위 값은 1분마다 새로 받고, 그대로여도 넘어간다
const tick = ref(0)
const roll = setInterval(() => document.hidden || tick.value++, 10_000)
onBeforeUnmount(() => clearInterval(roll))
const strip = ref(null)
const atStart = ref(true)
const atEnd = ref(true)
const edges = () => {
  const r = strip.value
  if (!r) return
  atStart.value = r.scrollLeft < 8
  atEnd.value = r.scrollLeft + r.clientWidth > r.scrollWidth - 8
}
const slide = (dir) => strip.value?.scrollBy({ left: dir * (strip.value.clientWidth + 22), behavior: still ? 'auto' : 'smooth' })   // 한 화면 (5칸 + 틈)씩
watch([strip, () => row.value?.data.length], edges, { immediate: true, flush: 'post' })
watch([view, platform, onSale, multi], () => strip.value?.scrollTo({ left: 0 }))   // 보기를 바꾸면 처음부터
let ro
onMounted(() => { ro = new ResizeObserver(edges); watch(strip, (r, old) => { old && ro.unobserve(old); r && ro.observe(r) }, { immediate: true }) })
onBeforeUnmount(() => ro?.disconnect())

// ── 채팅이 가장 뜨거운 게임: Twitch 시청자 많은 50개 중 분당 채팅이 많은 5개 ──
const { data: chatPool } = useLive(() => '/api/v1/trends?window=1h&sort=viewers&platform=twitch&limit=50')
const chatTop = computed(() => (chatPool.value?.data || []).filter((g) => g.chat_per_min != null)
  .sort((a, b) => b.chat_per_min - a.chat_per_min).slice(0, 5))
const chatMax = computed(() => chatTop.value[0]?.chat_per_min || 1)

const pct = (v) => `-${Math.round(v * 100)}%`
const picks = computed(() => data.value?.data.picks || [])

// 배너에서 넣은 스팀 ID를 추천 화면 첫 칸에 넣어 준다 (주소에는 남기지 않는다)
const router = useRouter()
const steamId = ref('')
function begin() {
  starter.value = steamId.value.trim()
  router.push('/party')
}
</script>

<template>
  <section class="phero home-hero">
    <div class="phero-bg">
      <Transition name="fade">
        <GameImg v-if="cur" :key="cur.app_id" :src="heroImg(cur)" :name="cur.name" :id="cur.app_id" :lazy="false" />
      </Transition>
    </div>
    <div class="phero-in in">
      <p v-if="cur" class="kick"><span class="badge">지금 {{ cur.rank ?? at + 1 }}위</span>{{ cur.name || '이름 확인 중' }} · {{ why(cur) }}</p>
      <h1>오늘 같이 할<br />게임을 한 번에.</h1>
      <p class="lede">혼자 또는 친구 2~8명, 스팀 플레이 기록으로<br />모두에게 맞는 게임을 골라 드려요.</p>
      <p v-if="totals?.meta.players_total" class="meta">지금 스팀에서 <b class="num"><RollText :text="num(totals.meta.players_total)" /></b>명이 게임 중,
        방송은 <b class="num" style="--i: 1"><RollText :text="num(totals.meta.viewers_total)" /></b>명이 보고 있어요.</p>
      <form class="hero-btns" @submit.prevent="begin">
        <span v-if="!account?.steam_profile" class="field-in"><input v-model="steamId" maxlength="200" aria-label="내 스팀 ID 또는 프로필 주소" placeholder="내 스팀 ID 또는 프로필 주소" /></span>
        <button class="btn">게임 찾기</button>
        <RouterLink v-if="cur" class="btn ghost" :to="`/games/${cur.app_id}`">지금 {{ cur.rank ?? at + 1 }}위 보기</RouterLink>
      </form>
      <p v-if="error && !data" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    </div>
    <div v-if="slides.length > 1" class="dots" role="group" aria-label="배너 넘기기">
      <button v-for="(g, i) in slides" :key="g.app_id" :class="{ a: i === at }" :aria-label="`${i + 1}위 ${g.name || ''}`" :aria-pressed="i === at" @click="go(i)" />
    </div>
  </section>

  <section class="in home-rank">
    <div class="vtabs" role="tablist" aria-label="순위 보기">
      <button v-for="(v, k) in VIEWS" :key="k" role="tab" :aria-selected="view === k" :class="{ a: view === k }" @click="view = k">
        <Icon :name="v[1]" :size="view === k ? 26 : 20" />{{ v[0] }}
      </button>
    </div>
    <div class="pills" role="group" aria-label="거르기">
      <template v-if="view !== 'players'">
        <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}</button>
        <hr />
      </template>
      <button :aria-pressed="onSale" @click="onSale = !onSale">할인 중</button>
      <button :aria-pressed="multi" @click="multi = !multi">여럿이 하는 게임</button>
      <span v-if="row && view === 'trend'" class="upd pills-note">{{ BASELINE[row.meta.baseline] || '평소' }} 대비 · {{ clock(row.meta.updated_at) }} 갱신</span>
    </div>
  </section>
  <div class="strip-wrap in">
    <p v-if="row && !row.data.length" class="sub">{{ view === 'trend' ? '지금 눈에 띄게 오르는 게임이 없어요.' : '보여 줄 게임이 없어요.' }}</p>
    <ol ref="strip" class="posters" @scroll.passive="edges">
      <li v-for="(g, i) in row?.data || []" :key="g.app_id" :style="{ '--i': i }">
        <RouterLink :to="`/games/${g.app_id}`" class="poster">
          <span v-tilt class="pimg"><GameImg :src="posterImg(g)" :name="g.name" :id="g.app_id" /><u v-if="g.discount_pct > 0" class="poff">{{ pct(g.discount_pct) }}</u></span>
          <b class="pname"><em>{{ g.rank }}</em><RollText :text="g.name || '이름 확인 중'" :tick="view === 'trend' ? tick : 0" /></b>
          <span class="pmeta">
            <span v-if="view === 'trend' && ratioOf(g.trend) != null" class="gold">{{ ratioOf(g.trend).toFixed(1) }}배</span>
            <span v-if="g.trend.viewers_now" title="방송 시청자"><Icon name="eye" :size="15" /><RollText :text="short(g.trend.viewers_now)" /></span>
            <span v-if="g.trend.players_now != null" title="스팀 동접"><Icon name="man" :size="14" /><RollText :text="short(g.trend.players_now)" /></span>
          </span>
        </RouterLink>
      </li>
    </ol>
    <button v-show="!atStart" class="strip-arr prev" aria-label="이전 게임들" @click="slide(-1)"><Icon name="prev" :size="22" /></button>
    <button v-show="!atEnd" class="strip-arr" aria-label="다음 게임들" @click="slide(1)"><Icon name="next" :size="22" /></button>
  </div>

  <MyParties v-if="parties.length || invited.length" class="in" />

  <section v-if="chatTop.length" class="sec in">
    <div class="shead">
      <div>
        <p class="k2">지금 어디가 제일 시끌벅적할까?</p>
        <h2><RouterLink to="/live">채팅이 가장 뜨거운 게임</RouterLink><Icon class="arrow-ne" name="ne" :size="17" /></h2>
      </div>
      <p class="rule">Twitch 시청자 많은 게임 50개 중, 방송 일부에서 센 분당 채팅 수<br />
        <template v-for="(l, i) in [...CHAT_LEVELS]" :key="l.cls">{{ i ? ' · ' : '' }}{{ l.label }} {{ l.range.replace('개', '') }}</template></p>
    </div>
    <ol class="chat">
      <li v-for="(g, i) in chatTop" :key="g.app_id" :class="{ c1: i === 0 }">
        <RouterLink :to="`/games/${g.app_id}`">
          <span v-if="i === 0" class="badge chat-live">지금 1위</span>
          <span v-if="i === 0" class="cimg"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></span>
          <span v-else class="r"><em>{{ i + 1 }}</em><i class="lv" :class="chatLevel(g.chat_per_min).cls">{{ chatLevel(g.chat_per_min).label }}</i></span>
          <span class="cbody">
            <b class="clip">{{ g.name || '이름 확인 중' }}</b>
            <span class="n num">{{ num(g.chat_per_min) }}<small>개 / 분</small></span>
          </span>
          <i v-if="i === 0" class="lv c1-lv" :class="chatLevel(g.chat_per_min).cls">{{ chatLevel(g.chat_per_min).label }}</i>
          <span class="cbar"><s :style="{ width: `${(g.chat_per_min / chatMax) * 100}%` }" /></span>
        </RouterLink>
      </li>
    </ol>
  </section>

  <section v-if="data?.data.sales.length" class="sec in">
    <div class="shead"><h2>방금 할인 시작</h2></div>
    <ul class="sales">
      <li v-for="g in data.data.sales.slice(0, 4)" :key="g.app_id">
        <RouterLink :to="`/games/${g.app_id}`">
          <span v-tilt class="th"><GameImg :src="headerImg(g)" :name="g.name" :id="g.app_id" /><u>{{ pct(g.discount_pct) }}</u></span>
          <b class="clip">{{ g.name || '이름 확인 중' }}</b>
          <span class="sp"><strong class="num">{{ won(g.price_krw) }}</strong><small>{{ clock(g.detected_at) }} 시작</small></span>
        </RouterLink>
      </li>
    </ul>
  </section>

  <section v-if="data" class="band">
    <div class="in">
      <h2>이번 주 파티픽에서<br />가장 많이 고른 게임</h2>
      <p v-if="!picks.length" class="pk-none">이번 주에는 아직 고른 게임이 없어요. 첫 번째로 골라 보세요!</p>
      <div v-else class="pk" :class="{ solo: picks.length === 1 }">
        <RouterLink class="frame" :to="`/games/${picks[0].app_id}`">
          <GameImg :src="heroImg(picks[0])" :name="picks[0].name" :id="picks[0].app_id" />
          <span class="cap"><b>{{ picks[0].name || '이름 확인 중' }}</b><small>최근 7일 {{ num(picks[0].final_picks_7d) }}번 선택</small></span>
        </RouterLink>
        <ol v-if="picks.length > 1">
          <li v-for="(g, i) in picks.slice(1, 5)" :key="g.app_id">
            <RouterLink :to="`/games/${g.app_id}`">
              <em>{{ i + 2 }}</em>
              <span class="pth"><GameImg :src="headerImg(g)" :name="g.name" :id="g.app_id" /></span>
              <span><b class="clip">{{ g.name || '이름 확인 중' }}</b><small>{{ num(g.final_picks_7d) }}번 선택</small></span>
            </RouterLink>
          </li>
        </ol>
      </div>
      <p class="mid"><RouterLink class="btn white" to="/party">우리 파티 게임 찾기</RouterLink></p>
    </div>
  </section>
</template>

<style>
.home-hero { height: 690px; }
.home-hero .phero-in { padding-top: 176px; }
.home-hero .phero-bg .fade-enter-active, .home-hero .phero-bg .fade-leave-active { transition: opacity .8s; }
.home-hero .phero-bg .fade-enter-from, .home-hero .phero-bg .fade-leave-to { opacity: 0; }
.home-hero h1 { font-size: 56px; line-height: 1.24; margin-top: 6px; }
.home-hero .lede { margin-top: 20px; }
.hero-btns { display: flex; gap: 12px; margin-top: 30px; flex-wrap: wrap; }
/* 배너의 스팀 ID 칸: 그림 위라 반투명하게 */
.hero-btns .field-in { width: min(330px, 100%); background: rgb(var(--bg-rgb) / .72); backdrop-filter: blur(6px); }
.dots { position: absolute; left: 0; right: 0; bottom: 44px; display: flex; gap: 10px; justify-content: center; }
.dots button { width: 42px; height: 5px; padding: 0; border: 0; border-radius: 4px; background: var(--line2); }
.dots button.a { background: var(--ink); }

.vtabs { display: flex; gap: 64px; border-bottom: 3px solid var(--line); padding-bottom: 18px; }
.vtabs button { display: flex; gap: 11px; align-items: center; border: 0; background: none; padding: 0; font-size: 18px; color: var(--muted); line-height: 32px; position: relative; white-space: nowrap; }
.vtabs button:hover { color: var(--ink); }
.vtabs button.a { color: var(--ink); font: 700 25px/32px var(--font); }
.vtabs button.a::after { content: ''; position: absolute; left: 0; right: 0; bottom: -21px; height: 3px; background: var(--violet2); }
.home-rank .pills { margin: 22px 0 28px; }
.pills-note { margin-left: auto; }

.strip-wrap { position: relative; }
.strip-wrap { container-type: inline-size; }
.posters { display: flex; gap: 22px; overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none; padding: 6px 0 10px; }
.posters::-webkit-scrollbar { display: none; }
.posters li { flex: 0 0 calc((100% - 88px) / 5); scroll-snap-align: start; min-width: 0; }   /* 탭 폭에 5칸 */
.poster { display: flex; flex-direction: column; }
.pimg { display: block; position: relative; width: 100%; aspect-ratio: 214 / 300; border-radius: 18px; overflow: hidden; margin-bottom: 16px; background: var(--panel2); }
.pimg img, .pimg .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; aspect-ratio: auto; }
.poff { position: absolute; right: 10px; top: 10px; background: var(--red); color: #fff; font-weight: 500; font-size: 14px; padding: 2px 9px; border-radius: 6px; text-decoration: none; }
.poster b { display: block; font-size: 17px; font-weight: 500; }
.poster .pname { display: flex; }
.pname .roll { flex: 1; min-width: 0; grid-template-columns: minmax(0, 1fr); }
.pname .roll > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.poster em { font-style: normal; font-weight: 700; color: var(--violet3); margin-right: 8px; }
.poster:hover b { color: var(--violet3); }
.pmeta { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; font-size: 13px; color: var(--muted); margin-top: 5px; }
.pmeta > span { display: inline-flex; gap: 5px; align-items: center; }
.pmeta .gold { font-weight: 500; }
.strip-arr { position: absolute; z-index: 2; right: -24px; top: calc(6px + (100cqw - 88px) / 5 * 300 / 214 / 2 - 24px); width: 48px; height: 48px; border-radius: 50%; border: 0; background: #fff; color: #1D1B21;
  display: grid; place-items: center; box-shadow: 0 6px 20px #0006; }
.strip-arr.prev { right: auto; left: -24px; }
.strip-arr:hover { transform: scale(1.06); }
@media (hover: none) { .strip-arr { display: none; } }

.chat { display: grid; grid-template-columns: 420px repeat(4, minmax(0, 1fr)); gap: 10px; }
.chat li > a { position: relative; display: flex; flex-direction: column; height: 150px; background: var(--panel2); border-radius: 14px; padding: 18px 18px 0; overflow: hidden; }
.chat li > a:hover { filter: brightness(1.12); }
.chat .c1 > a { background: var(--panel); flex-direction: row; align-items: center; gap: 20px; padding: 0 20px; }
.chat .cimg { width: 176px; flex: none; border-radius: 10px; overflow: hidden; }
.chat .cimg img { width: 100%; aspect-ratio: 460 / 215; object-fit: cover; }
.chat .cbody { display: flex; flex-direction: column; min-width: 0; }
.chat b { font-weight: 500; }
.chat .c1 b { font-size: 20px; }
.chat .n { font-weight: 500; font-size: 22px; line-height: 1.3; }
.chat .c1 .n { font: 700 32px/1.2 var(--font); color: var(--gold); }
.chat .n small { margin-left: 5px; font-weight: 300; }
.chat .r { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.chat em { font: 700 22px/1 var(--font); font-style: normal; color: var(--violet3); }
.chat-live { position: absolute; top: 12px; left: 20px; }
.c1-lv { position: absolute; right: 18px; top: 18px; }
.cbar { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: #00000040; }
.cbar s { display: block; height: 100%; background: var(--red); text-decoration: none; }

.sales { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 22px; }
.sales a { display: flex; flex-direction: column; min-width: 0; }
.sales .th { position: relative; display: block; margin-bottom: 14px; border-radius: 14px; overflow: hidden; }
.sales .th img, .sales .th .ph { width: 100%; aspect-ratio: 460 / 215; object-fit: cover; }
.sales u { position: absolute; right: 10px; bottom: 10px; background: var(--red); color: #fff; font-weight: 500; font-size: 18px; line-height: 1.3; padding: 3px 11px; border-radius: 7px; text-decoration: none; }
.sales b { font-size: 17px; font-weight: 500; }
.sales a:hover b { color: var(--violet3); }
.sales .sp { display: flex; justify-content: space-between; align-items: baseline; margin-top: 3px; gap: 8px; }
.sales strong { font-weight: 500; }

.band { margin-top: 100px; padding: 84px 0 88px; color: #fff; background: linear-gradient(168deg, #5A14AE 0 38%, #4C0F98 38.1%); }
.band h2 { text-align: center; font: 700 36px/1.35 var(--font); letter-spacing: -.02em; margin-bottom: 52px; }
.pk { display: grid; grid-template-columns: minmax(0, 700px) minmax(0, 1fr); gap: 64px; align-items: center; }
.frame { position: relative; display: block; }
.frame > img, .frame > .ph { width: 100%; height: 390px; object-fit: cover; aspect-ratio: auto; }
.frame::before, .frame::after { content: ''; position: absolute; width: 42px; height: 42px; border: 10px solid #fff; }
.frame::before { left: -16px; top: -16px; border-right: 0; border-bottom: 0; }
.frame::after { right: -16px; bottom: -16px; border-left: 0; border-top: 0; }
.cap { position: absolute; left: 0; right: 0; bottom: 0; padding: 80px 28px 24px; background: linear-gradient(transparent, #100818); display: flex; flex-direction: column; }
.cap b { font: 700 29px/1.35 var(--font); }
.cap small, .pk li small { color: #E9DEF8; font-size: 15px; }
.pk li a { display: grid; grid-template-columns: 22px 118px minmax(0, 1fr); gap: 16px; align-items: center; padding: 16px 0; border-top: 1px solid #ffffff2e; }
.pk li:first-child a { border: 0; }
.pk li a > span:last-child { display: flex; flex-direction: column; min-width: 0; }
.pk li a:hover b { text-decoration: underline; text-underline-offset: 3px; }
.pk li em { font: 700 20px/1 var(--font); font-style: normal; }
.pth { width: 118px; border-radius: 8px; overflow: hidden; }
.pth img, .pth .ph { width: 100%; aspect-ratio: 460 / 215; object-fit: cover; }
.pk li b { font-weight: 500; line-height: 1.35; }
.pk li small { font-size: 13px; color: #DCCAF4; }
.mid { text-align: center; margin-top: 52px; }
.pk-none { text-align: center; font-size: 17px; color: #E9DEF8; }
.pk.solo { grid-template-columns: minmax(0, 700px); justify-content: center; }

@media (max-width: 1000px) {
  .chat { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chat .c1 { grid-column: 1 / -1; }
  .sales { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pk { grid-template-columns: minmax(0, 1fr); gap: 32px; }
  .vtabs { gap: 28px; overflow-x: auto; }
  .posters li { flex-basis: calc((100% - 44px) / 3); }
  .strip-arr { top: calc(6px + (100cqw - 44px) / 3 * 300 / 214 / 2 - 24px); }
}
@media (max-width: 720px) {
  .home-hero { height: auto; min-height: 560px; }
  .home-hero h1 { font-size: 38px; }
  .vtabs button { font-size: 15px; } .vtabs button.a { font-size: 19px; }
  .posters li { flex-basis: 160px; }
  .frame > img, .frame > .ph { height: 240px; }
  .band h2 { font-size: 28px; }
}
</style>
