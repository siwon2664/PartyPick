<script setup>
import { nextTick, ref, watch } from 'vue'
import { clock, num, useLive } from '../api'
import ChatLegend from '../components/ChatLegend.vue'
import RankRow from '../components/RankRow.vue'
import PageHead from '../components/PageHead.vue'
import StreamList from '../components/StreamList.vue'

// 방송 탭: 플랫폼 하나를 고르면 위 (시청자 많은 게임)와 아래 (지금 방송 채널)가 같이 바뀐다.
// 위에서 게임을 누르면 아래 채널이 그 게임으로 걸러지고 그 자리로 내려간다. 해제하면 다시 위 목록으로 올라온다.
// 게임 이름은 상세 페이지 링크 (줄을 누르는 것과 따로)
const PLATFORMS = { all: '전체', twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const platform = ref('all')
const onSale = ref(false)   // 12/22 시험: 할인 중만
const multi = ref(false)    // 12/22 시험: 멀티 게임만
const picked = ref(null)
watch(platform, () => (picked.value = null))

// 12/22 시험: 플랫폼별 지금 방송 수 (스팀 게임에 이어진 방송, 성인 방송 제외)
const { data: counts } = useLive(() => '/api/v1/live-streams?limit=1')
const countOf = (k) => (k === 'all' ? counts.value?.meta.total : counts.value?.meta.by_platform?.[k])
const { data, error, load } = useLive(() => `/api/v1/trends?window=1h&sort=viewers&platform=${platform.value}&limit=10&on_sale=${onSale.value}&multi=${multi.value}`)
const viewers = (g) => g.trend.viewers_now
const top = ref(null)      // 시청자 많은 게임 칸
const below = ref(null)    // 지금 방송 칸
const go = (el) => nextTick(() => el?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
function pick(g) {
  if (picked.value?.app_id === g.app_id) return unpick()
  picked.value = g
  go(below.value)
}
function unpick() {
  picked.value = null
  go(top.value)
}
</script>

<template>
  <PageHead label="방송" tone="coin" title="지금 방송에서 많이 보는 게임.">Twitch · 치지직 · SOOP 지금 시청자 기준이에요. 1분마다 새로 고쳐요.</PageHead>

  <div class="toolbar">
    <div class="tabs" role="group" aria-label="방송 플랫폼">
      <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}<small v-if="countOf(k) != null" class="tab-n">{{ num(countOf(k)) }}</small></button>
    </div>
    <div class="tabs" role="group" aria-label="거르기">
      <button :aria-pressed="onSale" @click="onSale = !onSale">할인 중만</button>
      <button :aria-pressed="multi" @click="multi = !multi">멀티만</button>
    </div>
  </div>

  <section ref="top" class="jump">
    <p v-if="data" class="recent">{{ clock(data.meta.updated_at) }} 갱신 · 게임을 누르면 그 게임 방송으로 내려가요. 이름을 누르면 게임 정보로 가요.</p>
    <ChatLegend v-if="data?.data.length" />
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">지금 방송 중인 게임이 없어요.</p>
    <!-- 단위는 행마다 쓰지 않고 머리줄에 한 번만 -->
    <div v-if="data?.data.length" class="rank row5 with-chat rank-head" aria-hidden="true">
      <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">1위 대비</span><span class="big">시청자</span><span class="big chatcol">분당 채팅</span>
    </div>
    <ol v-if="data" class="ranks">
      <li v-for="g in data.data" :key="g.app_id">
        <!-- 안에 게임 이름 링크가 있어 button 대신 role=button (button 안에는 링크를 둘 수 없다) -->
        <div class="rank row5 with-chat" role="button" tabindex="0" :aria-pressed="picked?.app_id === g.app_id"
          @click="pick(g)" @keydown.enter.self.prevent="pick(g)" @keydown.space.self.prevent="pick(g)">
          <RankRow :g="g" :name-to="`/games/${g.app_id}`" :bar="viewers(g) / (viewers(data.data[0]) || 1)" :big="num(viewers(g))" chat>
            <span v-if="platform === 'all'" class="plats">
              <span v-for="p in g.platforms.filter((p) => p.viewers_now != null)" :key="p.platform" class="chip">{{ PLATFORMS[p.platform] }} <b>{{ num(p.viewers_now) }}</b></span>
            </span>
          </RankRow>
        </div>
      </li>
    </ol>
  </section>

  <section ref="below" class="jump below">
    <h3>지금 방송 <small v-if="picked" class="sub">· {{ picked.name }} <button class="ghost" @click="unpick">해제 ↑</button></small></h3>
    <StreamList :platform="platform" :app-id="picked?.app_id" :limit="30" />
  </section>
</template>
