<script setup>
import { ref } from 'vue'
import { clock, num, useLive } from '../api'
import ChatLegend from '../components/ChatLegend.vue'
import RankRow from '../components/RankRow.vue'
import PageHead from '../components/PageHead.vue'
import RollText from '../components/RollText.vue'

// 동접 탭: 선택지 없이 지금 스팀 동접 많은 순 30개. 줄을 누르면 게임 상세
const onSale = ref(false)   // 12/22 시험: 할인 중만
const multi = ref(false)    // 12/22 시험: 멀티 게임만
const { data, error, load } = useLive(() => `/api/v1/trends?window=1h&sort=players&limit=30&on_sale=${onSale.value}&multi=${multi.value}`)
const { data: genres, error: genreError } = useLive(() => '/api/v1/trends/genres')
</script>

<template>
  <PageHead label="동접" tone="coin" title="지금 스팀에서 많이 하는 게임.">스팀 동시 접속자 기준이에요. 1분마다 새로 고쳐요.</PageHead>

  <div class="toolbar">
    <div class="tabs" role="group" aria-label="거르기">
      <button :aria-pressed="onSale" @click="onSale = !onSale">할인 중만</button>
      <button :aria-pressed="multi" @click="multi = !multi">멀티만</button>
    </div>
  </div>

  <section>
    <p v-if="data" class="recent">
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
      <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
    </p>
    <ChatLegend v-if="data?.data.length" />
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">보여 줄 게임이 없어요.</p>
    <!-- 단위는 행마다 쓰지 않고 머리줄에 한 번만 -->
    <div v-if="data?.data.length" class="rank row5 with-chat rank-head" aria-hidden="true">
      <span class="no">#</span><span class="rimg" /><span class="who">게임</span><span class="rbar">1위 대비</span><span class="big">동접</span><span class="big chatcol">분당 채팅</span>
    </div>
    <ol v-if="data" class="ranks">
      <li v-for="(g, i) in data.data" :key="g.app_id" :style="{ '--i': i, '--step': '.05s' }">
        <RouterLink class="rank row5 with-chat" :to="`/games/${g.app_id}`">
          <RankRow :g="g" :bar="g.trend.players_now / (data.data[0].trend.players_now || 1)" :big="num(g.trend.players_now)" chat />
        </RouterLink>
      </li>
    </ol>
  </section>

  <section>
    <h3>장르별 스팀 접속자</h3>
    <p class="recent">게임 하나가 여러 장르에 들어가서 비율을 더하면 100%를 넘어요.</p>
    <p v-if="genreError && !genres" class="error" role="alert">{{ genreError }}</p>
    <ul v-if="genres" class="bars">
      <li v-for="(g, i) in genres.data" :key="g.genre" :style="{ '--i': i }">
        <span>{{ g.genre }}</span>
        <span class="track"><i :style="{ width: `${(g.players_now / genres.data[0].players_now) * 100}%` }" /></span>
        <span class="val"><RollText :text="`${num(g.players_now)}명 · ${Math.round(g.share * 100)}%`" /></span>
      </li>
    </ul>
  </section>
</template>
