<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { chatLevel, CHAT_LEVELS, clock, heroImg, num, short, useLive } from '../api'
import GameImg from '../components/GameImg.vue'
import RankRow from '../components/RankRow.vue'
import RollText from '../components/RollText.vue'

// 동접 (12/22 새 디자인): 배너 아래 보라 띠에 장르별 접속자가 방송 자막처럼 흐른다 → 1~3위 큰 카드 → 4~12위 줄 → 13~30위는 버튼으로
const onSale = ref(false)
const multi = ref(false)
const { data, error, load } = useLive(() => `/api/v1/trends?window=1h&sort=players&limit=30&on_sale=${onSale.value}&multi=${multi.value}`)
const { data: genres } = useLive(() => '/api/v1/trends/genres')
const top3 = computed(() => data.value?.data.slice(0, 3) || [])
const more = ref(false)
watch([onSale, multi], () => (more.value = false))
const rows = computed(() => data.value?.data.slice(3, more.value ? 30 : 12) || [])
const first = computed(() => data.value?.data[0]?.trend.players_now || 1)
const vs = (g) => {
  const r = g.trend?.players_vs_yesterday
  if (r == null) return null
  const pct = Math.round((r - 1) * 100)
  return { cls: pct > 0 ? 'up' : pct < 0 ? 'down' : 'same', text: pct === 0 ? '어제와 같아요' : `어제보다 ${pct > 0 ? '▲' : '▼'}${Math.abs(pct)}%` }
}

// ── 장르 띠: 같은 목록을 두 번 이어 붙이고 천천히 왼쪽으로 흘린다. 반을 지나면 처음으로 돌려 끝없이 이어 보이게.
// 마우스를 올리거나 손가락으로 밀면 멈추고, 화살표는 한 칸씩 넘긴다. '동작 줄이기'면 흐르지 않는다
const SHORT = { '대규모 멀티플레이어': '대규모 멀티' }
const gens = computed(() => genres.value?.data || [])
const gmax = computed(() => gens.value[0]?.players_now || 1)
const track = ref(null)
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
let raf = 0
let paused = false
let x = 0
function tick() {
  const el = track.value
  if (el && !paused && el.scrollWidth > el.clientWidth) {
    x += 0.5
    const half = el.scrollWidth / 2
    if (x >= half) x -= half
    el.scrollLeft = x
  }
  raf = requestAnimationFrame(tick)
}
onMounted(() => { if (!still) raf = requestAnimationFrame(tick) })
onBeforeUnmount(() => cancelAnimationFrame(raf))
const hold = (v) => { paused = v; if (!v && track.value) x = track.value.scrollLeft }
function step(dir) {
  const el = track.value
  if (!el) return
  const item = el.querySelector('.gi')?.offsetWidth || 260
  paused = true
  el.scrollBy({ left: dir * item, behavior: still ? 'auto' : 'smooth' })
  setTimeout(() => { x = el.scrollLeft; if (el.scrollLeft < 1 && dir < 0) x = el.scrollWidth / 2; paused = false }, 700)
}
</script>

<template>
  <section class="phero sub-hero players-hero">
    <div class="phero-bg"><GameImg v-if="top3[0]" :key="top3[0].app_id" :src="heroImg(top3[0])" :name="top3[0].name" :id="top3[0].app_id" :lazy="false" /></div>
    <div class="phero-in in">
      <p class="kick">동접</p>
      <h1>지금 스팀에서 많이 하는 게임.</h1>
      <p class="lede">스팀 동시 접속자 기준이에요. 1분마다 새로 고쳐요.</p>
      <p v-if="genres?.meta.players_total" class="tot"><small>지금 스팀에서 게임 중</small><b class="num"><RollText :text="num(genres.meta.players_total)" /><span>명</span></b></p>
    </div>
    <div v-if="gens.length" class="gtick">
      <div class="tl"><p class="lv0"><span class="pd" />LIVE</p><p class="lt">장르별 접속자</p><p class="ls">더하면 100%를 넘어요</p></div>
      <div ref="track" class="tr" @mouseenter="hold(true)" @mouseleave="hold(false)" @touchstart.passive="hold(true)" @touchend.passive="hold(false)"
        @focusin="hold(true)" @focusout="hold(false)">
        <template v-for="copy in 2" :key="copy">
          <span v-for="(g, k) in gens" :key="`${copy}-${g.genre}`" class="gi" :class="{ t1: k === 0 }" :aria-hidden="copy === 2">
            <i>{{ k + 1 }}</i>
            <span class="tx">
              <span class="g1"><em>{{ SHORT[g.genre] || g.genre }}</em><b>{{ g.share == null ? '-' : `${Math.round(g.share * 100)}%` }}</b></span>
              <span class="g2"><s><u :style="{ width: `${(g.players_now / gmax) * 100}%` }" /></s><small>{{ short(g.players_now) }} 명</small></span>
            </span>
          </span>
        </template>
      </div>
      <span class="fadeL" aria-hidden="true" /><span class="fadeR" aria-hidden="true" />
      <button class="ab L" aria-label="이전 장르" @click="step(-1)">‹</button>
      <button class="ab R" aria-label="다음 장르" @click="step(1)">›</button>
    </div>
  </section>

  <div class="in players">

    <section class="sec">
      <div class="shead">
        <h2>동접 많은 게임 TOP 30</h2>
        <p class="chat-rule">분당 채팅 (Twitch 방송 일부)
          <span v-for="l in CHAT_LEVELS" :key="l.cls" class="chat-item"><i class="lv" :class="l.cls">{{ l.label }}</i>{{ l.range.replace('개 이상', '+').replace('개 미만', ' 미만').replace('개', '') }}</span>
        </p>
      </div>
      <div class="toolbar ptool">
        <div class="pills boxed" role="group" aria-label="거르기">
          <button :aria-pressed="!onSale && !multi" @click="onSale = multi = false">전체</button>
          <button :aria-pressed="onSale" @click="onSale = !onSale">할인 중만</button>
          <button :aria-pressed="multi" @click="multi = !multi">멀티만</button>
        </div>
        <p v-if="data" class="upd">
          <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
          <template v-else><span class="live-dot" /><b>{{ clock(data.meta.updated_at) }}</b> 갱신</template>
        </p>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
      <p v-if="!data && !error" class="status-box">불러오는 중…</p>
      <p v-if="data && !data.data.length" class="status-box">보여 줄 게임이 없어요.</p>

      <ol v-if="top3.length" class="top3">
        <li v-for="(g, i) in top3" :key="g.app_id" :class="`p${i + 1}`">
          <RouterLink :to="`/games/${g.app_id}`">
            <GameImg :src="heroImg(g)" :name="g.name" :id="g.app_id" :lazy="false" />
            <span class="tp"><em>{{ i + 1 }}위</em><u v-if="g.discount_pct > 0">-{{ Math.round(g.discount_pct * 100) }}%</u></span>
            <span class="ov">
              <b class="nm">{{ g.name || '이름 확인 중' }}</b>
              <span class="pn num"><RollText :text="num(g.trend.players_now)" /><small>명이 게임 중</small></span>
              <span class="mt">
                <small v-if="vs(g)" class="vs" :class="vs(g).cls">{{ vs(g).text }}</small><span v-else />
                <span v-if="chatLevel(g.chat_per_min)" class="cl"><i class="lv" :class="chatLevel(g.chat_per_min).cls">{{ chatLevel(g.chat_per_min).label }}</i><small>분당 {{ num(g.chat_per_min) }}개</small></span>
              </span>
            </span>
          </RouterLink>
        </li>
      </ol>

      <div v-if="rows.length" class="rank with-chat rank-head" aria-hidden="true">
        <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">1위 대비</span><span class="big">동접</span><span class="big chatcol">분당 채팅</span>
      </div>
      <ol class="ranks">
        <li v-for="g in rows" :key="g.app_id">
          <RouterLink class="rank with-chat" :to="`/games/${g.app_id}`">
            <RankRow :g="g" :bar="g.trend.players_now / first" :big="num(g.trend.players_now)" chat />
          </RouterLink>
        </li>
      </ol>
      <p v-if="data && data.data.length > 12" class="more">
        <button class="btn ghost" :aria-expanded="more" @click="more = !more">{{ more ? '12위까지만 보기' : `13위부터 ${data.data.length}위까지 보기` }}</button>
      </p>
    </section>
  </div>
</template>

<style>
.players-hero { height: 420px; }
.players-hero .phero-in { height: 100%; }
.tot { position: absolute; right: 0; bottom: 110px; text-align: right; display: flex; flex-direction: column; }
.tot small { font-size: 14px; color: var(--soft); }
.tot b { font: 700 44px/1.1 var(--font); letter-spacing: -.01em; }
.tot b > span:not(.roll) { font-size: 20px; margin-left: 4px; }
.gtick { position: absolute; z-index: 3; left: 0; right: 0; bottom: 0; height: 88px; display: flex; color: #fff;
  background: linear-gradient(90deg, #4B12A8, #7A2BEA 40%, #6A22D6); border-top: 2px solid #FFC94D; overflow: hidden; }
.tl { flex: none; width: max(340px, calc((100% - 1200px) / 2 + 220px)); padding-left: max(24px, calc((100% - 1200px) / 2)); display: flex; flex-direction: column; justify-content: center;
  background: var(--bg); color: var(--ink); clip-path: polygon(0 0, 100% 0, calc(100% - 30px) 100%, 0 100%); position: relative; z-index: 2; }
.lv0 { display: flex; align-items: center; gap: 7px; font: 700 12px/1 var(--font); color: #FF5470; letter-spacing: .08em; }
.pd { width: 8px; height: 8px; border-radius: 50%; background: var(--red); box-shadow: 0 0 0 4px #FF274740; }
.lt { font: 700 19px/1.3 var(--font); margin-top: 5px; }
.ls { font-size: 12px; color: var(--muted); }
.tr { flex: 1; min-width: 0; display: flex; align-items: center; white-space: nowrap; padding-left: 86px; overflow-x: auto; scrollbar-width: none; }
.tr::-webkit-scrollbar { display: none; }
.gi { display: flex; align-items: center; gap: 14px; padding: 0 30px 0 28px; position: relative; flex: none; }
.gi::after { content: ''; position: absolute; right: -4px; width: 8px; height: 8px; background: #ffffff59; transform: rotate(45deg); }
.gi > i { display: flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 50%; background: #ffffff26; font: 700 15px var(--font); font-style: normal; }
.tx { display: flex; flex-direction: column; gap: 6px; }
.g1 { display: flex; align-items: baseline; gap: 10px; }
.g1 em { font: 500 18px var(--font); font-style: normal; }
.g1 b { font: 700 30px/1 var(--font); }
.g2 { display: flex; align-items: center; gap: 10px; }
.g2 s { display: block; width: 110px; height: 5px; border-radius: 3px; background: #ffffff33; overflow: hidden; }
.g2 u { display: block; height: 100%; background: #fff; border-radius: 3px; }
.g2 small { font-size: 12.5px; color: #E5D4FF; }
.gi.t1 > i { background: #FFC94D; color: #1B1100; }
.gi.t1 b { color: #FFC94D; }
.gi.t1 u { background: #FFC94D; }
.fadeL { position: absolute; left: calc(max(340px, calc((100% - 1200px) / 2 + 220px)) - 10px); top: 0; bottom: 0; width: 90px; background: linear-gradient(270deg, transparent, #4B12A8 60%); z-index: 1; pointer-events: none; }
.fadeR { position: absolute; right: 0; top: 0; bottom: 0; width: max(120px, calc((100% - 1200px) / 2 + 60px)); background: linear-gradient(90deg, transparent, #5E1BC8 62%); z-index: 1; pointer-events: none; }
.ab { position: absolute; z-index: 3; top: 50%; transform: translateY(-50%); width: 36px; height: 60px; border: none; background: none; color: #fff;
  font: 300 64px/1 var(--font); display: flex; align-items: center; justify-content: center; padding: 0 0 8px; text-shadow: 0 2px 10px #0008; }
.ab:hover { color: #FFC94D; }
.ab.L { left: max(340px, calc((100% - 1200px) / 2 + 220px)); }
.ab.R { right: max(24px, calc((100% - 1200px) / 2)); }

.players .ptool { margin: 0 0 22px; }   /* 12/23: 거르기는 아래 순위표에만 걸려서 표 제목 아래로 옮김 */
.players .sec { padding-top: 56px; }
.players .shead { align-items: center; margin-bottom: 18px; }
.top3 { display: grid; grid-template-columns: 1.25fr 1fr 1fr; gap: 16px; margin-bottom: 26px; }
.top3 li > a { position: relative; display: block; height: 330px; border-radius: 20px; overflow: hidden; background: var(--panel); }
.top3 li > a > img, .top3 li > a > .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; aspect-ratio: auto; transition: transform .4s; }
.top3 li > a:hover > img { transform: scale(1.04); }
.top3 li > a::after { content: ''; position: absolute; inset: 0; background: linear-gradient(0deg, var(--bg) 6%, rgb(var(--bg-rgb) / .85) 34%, transparent 70%); }
.top3 .p1 > a { box-shadow: 0 0 0 2px var(--violet2); }
.top3 .tp em { font-size: 17px; padding: 8px 14px; }
.top3 .p1 .tp em { background: linear-gradient(90deg, #F0B04F, #FF8A3D); color: #1B1100; }
.top3 .tp u { background: var(--red); color: #fff; font: 500 16px/1.3 var(--font); padding: 3px 10px; border-radius: 7px; text-decoration: none; margin-left: auto; }
.top3 .ov { left: 24px; right: 24px; display: flex; flex-direction: column; }
.top3 .pn { font: 700 38px/1.15 var(--font); margin-top: 4px; }
.top3 .p1 .pn { font-size: 46px; }
.top3 .pn small { font: 300 15px var(--font); margin-left: 8px; color: var(--soft); }
.top3 .mt { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 8px; }
.top3 .vs { font-weight: 500; font-size: 13px; }
.top3 .vs.up { color: var(--green-ink); } .top3 .vs.down { color: var(--red); }
.top3 .cl { display: flex; gap: 8px; align-items: center; }
.players .rank .rbar i { background: linear-gradient(90deg, #1F8FD6, #7FD3FF); }
.players .rank .big b { font-size: 22px; }
@media (max-width: 1000px) {
  .top3 { grid-template-columns: minmax(0, 1fr); }
  .tl { width: 220px; }
  .fadeL, .ab.L { left: 220px; }
}
@media (max-width: 720px) {
  .players-hero { height: 470px; }
  .tot { position: static; margin-top: 18px; text-align: left; }
  .tl { display: none; }
  .fadeL { display: none; }
  .ab.L { left: 8px; }
  .tr { padding-left: 40px; }
}
</style>
