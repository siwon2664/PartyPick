<script setup>
import { clock, num, useLive } from '../api'
import GameImg from '../components/GameImg.vue'
import LineChart from '../components/LineChart.vue'
import PageHead from '../components/PageHead.vue'

// 동접 탭: 선택지 없이 지금 스팀 동접 많은 순 30개. 줄을 누르면 게임 상세
const { data, error, load } = useLive(() => '/api/v1/trends?window=1h&sort=players&limit=30')
const { data: genres, error: genreError } = useLive(() => '/api/v1/trends/genres')
const series = (g) => g.series.map((p) => ({ at: p.at, value: p.players }))
</script>

<template>
  <PageHead label="동접" tone="coin" title="지금 스팀에서 많이 하는 게임.">스팀 동시 접속자 기준이에요. 1분마다 새로 고쳐요.</PageHead>

  <section>
    <h3><i class="ld" />동접 많은 순</h3>
    <p v-if="data" class="recent">
      <span v-if="data.meta.delayed" class="warn">데이터 지연, 마지막 갱신 {{ clock(data.meta.updated_at) }}</span>
      <template v-else>{{ clock(data.meta.updated_at) }} 갱신</template>
    </p>
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">보여 줄 게임이 없어요.</p>
    <ol v-if="data" class="ranks">
      <li v-for="g in data.data" :key="g.app_id">
        <RouterLink class="rank wide" :to="`/games/${g.app_id}`">
          <span class="no">{{ g.rank }}</span>
          <span class="rimg"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></span>
          <span class="who"><b class="clip">{{ g.name || '이름 확인 중' }}</b></span>
          <span class="big"><b class="num">{{ num(g.trend.players_now) }}</b><small>동접</small></span>
          <LineChart mini :points="series(g)" />
        </RouterLink>
      </li>
    </ol>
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
