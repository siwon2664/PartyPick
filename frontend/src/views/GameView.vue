<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { CHAT_LEVELS, chatLevel, clock, get, maxPlayers, num, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import GameMedia from '../components/GameMedia.vue'
import LineChart from '../components/LineChart.vue'
import RollText from '../components/RollText.vue'
import StreamList from '../components/StreamList.vue'
import TrendBadge from '../components/TrendBadge.vue'

// 게임 상세: 위에 제목, 왼쪽 넓은 칸에 이미지·설명·실시간·그래프·할인 기록·방송, 오른쪽 좁은 칸에 가격·요약 정보·비슷한 게임
const route = useRoute()
const id = computed(() => Number(route.params.id))
const { data, error, load } = useLive(() => `/api/v1/games/${id.value}`)
const d = computed(() => data.value?.data)
const g = computed(() => d.value?.game)

const SPANS = { '1h': '1시간', '1d': '1일', '7d': '7일' }   // 30일은 뺌 (12/22, 발표까지 모은 기간이 5일 남짓)
const span = ref('7d')   // 추이 기본은 7일 (12/22, 급상승 탭과 같게)
const series = computed(() => {
  const s = d.value?.series
  if (!s) return []
  // 1일은 5분 칸, 7일은 20분 평균 (모은 기록 그대로에 가깝게). 없으면 7일은 예전처럼 하루 칸
  if (span.value === '1h') return s['1h']
  return s[`${span.value}_fine`] ?? (span.value === '7d' ? s['30d'].slice(-7) : [])
})
const chatLv = computed(() => chatLevel(d.value?.live?.chat_per_min))
const pick = (key) => series.value.map((p) => ({ at: p.at, value: p[key] }))
const pricePoints = computed(() => (d.value?.prices || []).map((p) => ({ at: p.at, value: p.price_krw })))

const pct = (v) => `${Math.round(v * 100)}%`
// 지금 할인 중이면 끝나는 날까지 남은 기간 (D-3, 오늘 끝). 게임 정보의 discount_end_at (12/22부터 가격 수집 때 채움),
// 없으면 가장 최근 할인 시작 기록의 끝나는 날
const saleEnd = computed(() => {
  const end = g.value?.discount_pct && (g.value.discount_end_at || d.value?.sales?.[0]?.discount_end_at)
  if (!end) return null
  const days = Math.ceil((new Date(end) - Date.now()) / 86400000)
  if (days < 0) return null
  return { text: days === 0 ? '오늘 끝' : `D-${days}`, until: end }
})
// 할인 전 가격: 스팀 값 (initial_krw, 12/22부터)이 있으면 그것, 없으면 할인가와 할인율로 거꾸로 구한다 (100원 단위)
const initial = computed(() => {
  const x = g.value
  if (!x?.discount_pct) return null
  if (x.initial_krw) return x.initial_krw
  return x.price_krw ? Math.round(x.price_krw / (1 - x.discount_pct) / 100) * 100 : null
})
const date = (iso) => (iso ? `${+iso.slice(5, 7)}/${+iso.slice(8, 10)}` : '-')
const lowest = computed(() => {
  const ps = (d.value?.prices || []).filter((p) => p.price_krw != null)
  return ps.length ? ps.reduce((a, b) => (b.price_krw < a.price_krw ? b : a)) : null
})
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
</script>

<template>
  <p v-if="error && !data" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
  <p v-else-if="!g" class="sub">게임 정보를 불러오는 중…</p>

  <article v-else class="gv">
    <header class="gv-head">
      <h2 class="ptitle">{{ g.name }}</h2>
      <p v-if="g.name_en && g.name_en !== g.name" class="sub">({{ g.name_en }})</p>
    </header>

    <div class="gv-grid">
      <div class="gv-main">
        <GameMedia :media="d.media" :game="g" />

        <section v-if="g.description">
          <h3>게임 설명</h3>
          <p class="gv-desc">{{ g.description }}</p>
        </section>

        <section class="win">
          <div class="win-bar"><span>지금 상황</span></div>
          <div class="win-body">
            <p v-if="!d.live" class="sub">이 게임은 실시간 값을 모으지 않아요.</p>
            <template v-else>
              <p class="gv-line"><TrendBadge :trend="d.live.trend" /> <small class="sub">{{ clock(d.live.updated_at) }} 갱신</small></p>
              <div class="boxes">
                <div><b class="num"><RollText :text="num(d.live.trend.viewers_now)" /></b><small>시청자</small></div>
                <div style="--i: 1"><b class="num"><RollText :text="num(d.live.trend.players_now)" /></b><small>동접</small></div>
                <div><b class="num">{{ d.live.recent_positive_ratio == null ? '-' : pct(d.live.recent_positive_ratio) }}</b><small>최근 30일 평가</small></div>
                <div :title="chatLv ? `분당 채팅 ${num(d.live.chat_per_min)}개 (Twitch 방송 일부 기준). ${CHAT_LEVELS.map((l) => `${l.label} ${l.range}`).reverse().join(' · ')}` : '채팅을 세는 방송이 없어요'">
                  <b v-if="chatLv"><span class="lv" :class="chatLv.cls">{{ chatLv.label }}</span></b><b v-else class="num">-</b>
                  <small>분당 채팅{{ chatLv ? ` ${num(d.live.chat_per_min)}개` : '' }}</small>
                </div>
              </div>
              <p v-if="d.live.platforms.some((p) => p.viewers_now)" class="gv-plats sub">
                <span v-for="p in d.live.platforms.filter((p) => p.viewers_now)" :key="p.platform">{{ { twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }[p.platform] }} <RollText :text="num(p.viewers_now)" /></span>
              </p>
            </template>
          </div>
        </section>

        <section>
          <div class="gv-sec">
            <h3>추이</h3>
            <div class="tabs" role="group" aria-label="기간">
              <button v-for="(name, k) in SPANS" :key="k" :aria-pressed="span === k" @click="span = k">{{ name }}</button>
            </div>
          </div>
          <div class="charts">
            <LineChart :points="pick('viewers')" label="방송 시청자" />
            <LineChart :points="pick('players')" label="스팀 동접" />
          </div>
        </section>

        <section>
          <h3>가격 · 할인 기록</h3>
          <p class="sub">12월 19일부터 모은 기록이에요. 그 전 할인은 아직 몰라요.</p>
          <div class="charts">
            <p v-if="g.is_free" class="sub">무료 게임이라 가격이 바뀌지 않아요.</p>
            <LineChart v-else :points="pricePoints" label="날마다 최저가" />
            <div>
              <p v-if="lowest" class="gv-line">모은 기간 최저가 <b class="money">{{ won(lowest.price_krw) }}</b> <small class="sub">{{ date(lowest.at) }}</small></p>
              <p v-if="!d.sales.length" class="sub">모은 기간에 할인을 시작한 기록이 없어요.</p>
              <ul v-else class="lines">
                <li v-for="s in d.sales" :key="s.detected_at" class="lite-row">
                  <span>{{ date(s.detected_at) }} 할인 시작<small v-if="s.discount_end_at" class="sub"> · {{ date(s.discount_end_at) }}까지</small></span>
                  <span><span class="money off">-{{ pct(s.discount_pct) }}</span><span class="money">{{ won(s.price_krw) }}</span></span>
                </li>
              </ul>
            </div>
          </div>
        </section>

        <section>
          <h3><i class="ld" />지금 방송</h3>
          <StreamList :app-id="g.app_id" />
        </section>
      </div>

      <aside class="gv-side">
        <!-- 가격과 버튼은 늘 보이게 오른쪽 맨 위 -->
        <div class="gv-buy">
          <span v-if="saleEnd" class="gv-dday" :title="`할인이 ${date(saleEnd.until)}에 끝나요`">할인 {{ saleEnd.text }} <small>({{ date(saleEnd.until) }}까지)</small></span>
          <p class="gv-now"><span v-if="g.discount_pct" class="gv-off">-{{ pct(g.discount_pct) }}</span>
            <span class="gv-price"><s v-if="initial">{{ won(initial) }}</s><b>{{ won(g.price_krw) }}</b></span></p>
          <a class="search sm" :href="store" target="_blank" rel="noopener noreferrer">스팀에서 보기</a>
          <RouterLink v-if="partyTags" class="btn2 sm" :to="{ path: '/party', query: { tags: partyTags } }">이런 게임으로 파티 추천</RouterLink>
        </div>
        <div class="win">
          <div class="win-body">
            <dl class="gv-info">
              <dt>출시일</dt><dd>{{ g.release_date || '-' }}</dd>
              <dt>인원</dt><dd>{{ players(g) }}</dd>
              <dt>멀티</dt><dd>{{ modes(g) }}</dd>
              <dt>한국어</dt><dd>{{ g.korean ? '지원' : '미지원' }}</dd>
              <dt>평가</dt><dd>{{ g.positive_ratio == null ? '-' : `${pct(g.positive_ratio)} 좋아요` }} <small class="sub">({{ num(g.review_count) }})</small></dd>
              <dt>플랫폼</dt><dd>{{ (g.platforms || []).map((p) => ({ windows: 'Windows', mac: 'macOS', linux: 'Linux' })[p] || p).join(', ') || '-' }}</dd>
            </dl>
            <div v-if="g.tags?.length" class="gv-tags">
              <span v-for="t in g.tags.slice(0, 16)" :key="t" class="chip">{{ t }}</span>
            </div>
          </div>
        </div>
        <div v-if="similar.length" class="win">
          <div class="win-bar"><span>비슷한 게임</span></div>
          <ul class="gv-similar">
            <li v-for="x in similar" :key="x.app_id"><RouterLink :to="`/games/${x.app_id}`">
              <span class="cover"><GameImg :src="x.header_image" :name="x.name" :id="x.app_id" /></span>
              <span><b class="clip">{{ x.name }}</b><small>{{ x.is_free ? '무료' : won(x.price_krw) }}<template v-if="x.positive_pct != null"> · 평가 {{ x.positive_pct }}%</template></small></span>
            </RouterLink></li>
          </ul>
        </div>
      </aside>
    </div>
  </article>
</template>
