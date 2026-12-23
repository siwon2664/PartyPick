<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { CHAT_LEVELS, clock, heroImg, num, PLATFORM_NAMES, useLive } from '../api'
import GameImg from '../components/GameImg.vue'
import RankRow from '../components/RankRow.vue'
import RollText from '../components/RollText.vue'
import StreamList from '../components/StreamList.vue'

// 방송 (12/22 새 디자인): 플랫폼 하나를 고르면 위 (시청자 많은 게임 TOP 10)와 아래 (지금 방송 채널)가 같이 바뀐다.
// 위에서 게임을 누르면 아래 채널이 그 게임으로 걸러지고 그 자리로 내려간다. 해제하면 다시 위 목록으로 올라온다.
// 게임 이름은 상세 페이지 링크 (줄을 누르는 것과 따로). 급상승의 '이 게임 방송 보기'는 ?game=번호로 온다
const PLATFORMS = { all: '전체', ...PLATFORM_NAMES }
const platform = ref('all')
const onSale = ref(false)
const multi = ref(false)
const picked = ref(null)
watch(platform, () => (picked.value = null))
const route = useRoute()

const { data, error, load } = useLive(() => `/api/v1/trends?window=1h&sort=viewers&platform=${platform.value}&limit=10&on_sale=${onSale.value}&multi=${multi.value}`)
const viewers = (g) => g.trend.viewers_now
const top = ref(null)      // 시청자 많은 게임 칸
const below = ref(null)    // 지금 방송 칸
const still = matchMedia('(prefers-reduced-motion: reduce)').matches
const go = (r) => nextTick(() => r.value?.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' }))
function pick(g) {
  if (picked.value?.app_id === g.app_id) return unpick()
  picked.value = g
  go(below)
}
function unpick() {
  picked.value = null
  go(top)
}
// ?game=번호로 들어오면 그 게임을 골라 둔 채로 아래 방송 칸으로 내려간다 (순위에 없어도 방송은 거른다)
const fromQuery = Number(route.query.game) || null
if (fromQuery) {
  picked.value = { app_id: fromQuery, name: null }
  let done = false
  watch(data, (d) => {
    if (!d || done) return
    done = true
    picked.value = d.data.find((g) => g.app_id === fromQuery) ?? picked.value
    go(below)
  }, { immediate: true })
}
const banner = computed(() => data.value?.data[0])
// 방송 더 보기: 12개씩 늘린다 (API 최대 50)
const limit = ref(12)
watch([platform, () => picked.value?.app_id], () => (limit.value = 12))
const LEGEND = [...CHAT_LEVELS]
</script>

<template>
  <section class="phero sub-hero">
    <div class="phero-bg"><GameImg v-if="banner" :key="banner.app_id" :src="heroImg(banner)" :name="banner.name" :id="banner.app_id" :lazy="false" /></div>
    <div class="phero-in in">
      <p class="kick">방송 <span class="badge round">● LIVE</span></p>
      <h1>지금 방송에서 많이 보는 게임.</h1>
      <p class="lede">Twitch · 치지직 · SOOP 지금 시청자 기준이에요. 1분마다 새로 고쳐요.</p>
    </div>
  </section>

  <div class="in live">
    <div class="toolbar">
      <div class="pills boxed" role="group" aria-label="방송 플랫폼과 거르기">
        <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}</button>
        <hr />
        <button :aria-pressed="onSale" @click="onSale = !onSale">할인 중만</button>
        <button :aria-pressed="multi" @click="multi = !multi">멀티만</button>
      </div>
      <p v-if="data" class="upd">
        <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
        <template v-else><span class="live-dot" /><b>{{ clock(data.meta.updated_at) }}</b> 갱신</template><br />게임을 누르면 그 게임 방송으로 내려가요
      </p>
    </div>

    <section ref="top" class="sec jump">
      <div class="shead">
        <h2>시청자 많은 게임 TOP 10</h2>
        <p class="chat-rule">분당 채팅 (Twitch 방송 일부)
          <span v-for="l in LEGEND" :key="l.cls" class="chat-item"><i class="lv" :class="l.cls">{{ l.label }}</i>{{ l.range.replace('개 이상', '+').replace('개 미만', ' 미만').replace('개', '') }}</span>
        </p>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
      <p v-if="!data && !error" class="status-box">불러오는 중…</p>
      <p v-if="data && !data.data.length" class="status-box">지금 방송 중인 게임이 없어요.</p>
      <div v-if="data?.data.length" class="rank with-chat rank-head" aria-hidden="true">
        <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">1위 대비</span><span class="big">시청자</span><span class="big chatcol">분당 채팅</span>
      </div>
      <ol v-if="data" class="ranks">
        <li v-for="g in data.data" :key="g.app_id">
          <!-- 안에 게임 이름 링크가 있어 button 대신 role=button (button 안에는 링크를 둘 수 없다) -->
          <div class="rank with-chat" role="button" tabindex="0" :aria-pressed="picked?.app_id === g.app_id"
            @click="pick(g)" @keydown.enter.self.prevent="pick(g)" @keydown.space.self.prevent="pick(g)">
            <RankRow :g="g" :name-to="`/games/${g.app_id}`" :bar="viewers(g) / (viewers(data.data[0]) || 1)" :big="num(viewers(g))" chat>
              <span v-if="platform === 'all'" class="plats">
                <span v-for="p in g.platforms.filter((p) => p.viewers_now != null)" :key="p.platform" class="chip" :class="p.platform">{{ PLATFORMS[p.platform] }} <b class="num"><RollText :text="num(p.viewers_now)" /></b></span>
              </span>
            </RankRow>
          </div>
        </li>
      </ol>
    </section>

    <section ref="below" class="sec jump below">
      <div class="shead">
        <h2>지금 방송</h2>
        <p v-if="picked" class="pickbar">고른 게임 <b>{{ picked.name || `게임 ${picked.app_id}` }}</b><button class="x" @click="unpick">해제 ↑</button></p>
      </div>
      <StreamList :platform="platform" :app-id="picked?.app_id" :limit="limit" />
      <p v-if="limit < 48" class="more"><button class="btn ghost" @click="limit += 12">방송 더 보기</button></p>
    </section>
  </div>
</template>

<style>
.badge.round { border-radius: 20px; padding: 3px 11px; margin-left: 4px; }
.live .toolbar { margin-top: 6px; }
.live .sec { padding-top: 56px; }
.jump { scroll-margin-top: 0; }   /* 12/23: 위 바가 따라오지 않아서 0. 24px이면 위 칸 마지막 줄이 걸쳐 보였음 */
.jump.below { min-height: calc(100vh - 60px); } /* 방송을 새로 불러오는 동안 짧아져 끝까지 못 내려가는 일을 막는다 */
.live .shead { align-items: center; margin-bottom: 18px; }
.live .chat-rule { gap: 6px 14px; }
.pickbar { display: flex; align-items: center; gap: 12px; background: var(--panel); border-radius: 40px; padding: 6px 8px 6px 20px; font-size: 15px; }
.pickbar b { color: var(--violet-ink); font-weight: 500; }
.pickbar .x { border: 0; background: var(--chip); border-radius: 30px; padding: 6px 16px; font-weight: 500; font-size: 14px; }
.pickbar .x:hover { filter: brightness(1.2); }
</style>
