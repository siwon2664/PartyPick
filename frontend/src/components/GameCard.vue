<script setup>
import { computed } from 'vue'
import { maxPlayers } from '../api'
import GameImg from './GameImg.vue'

// live: 12/22 시험. 지금 방송 값 ({ viewers_now }), 없으면 안 씀
const { game: g, live, crew } = defineProps({ game: { type: Object, required: true }, live: Object, crew: Number })
// 저장한 추천을 열면 카드를 그린 뒤에 새 가격이 온다
const price = computed(() => (g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`))
// 모두 새로 살 때 드는 돈 (추천은 파티원 누구도 없는 게임만 나온다)
const total = computed(() => (crew > 1 && !g.is_free && g.price_krw ? `${crew}명 총 ${(g.price_krw * crew).toLocaleString()}원` : ''))
</script>

<template>
  <li v-tilt class="card">
    <RouterLink class="cover" :to="`/games/${g.app_id}`">
      <GameImg :src="g.header_image" :name="g.name" :id="g.app_id" />
      <span v-if="$slots.badge" class="rk"><slot name="badge" /></span>
    </RouterLink>
    <div class="card-body">
      <h3 class="cname"><RouterLink :to="`/games/${g.app_id}`">{{ g.name }}</RouterLink></h3>
      <p class="key">
        <span><b>{{ price }}</b><span v-if="g.discount_pct > 0" class="sale-tag">할인 -{{ Math.round(g.discount_pct * 100) }}%</span></span>
        <span>{{ g.max_players ? maxPlayers(g.max_players, '인') : '인원 확인 필요' }}</span>
        <span v-if="total">{{ total }}</span>
        <span v-if="g.korean">한국어</span>
        <span v-if="g.positive_pct != null">평가 {{ g.positive_pct }}%</span>
        <a :href="`https://store.steampowered.com/app/${g.app_id}`" target="_blank" rel="noopener noreferrer" :aria-label="`${g.name} 스팀 상점`">스팀 ↗</a>
      </p>
      <p v-if="g.tags?.length" class="tags"><span v-for="t in g.tags" :key="t" class="tag">{{ t }}</span></p>
      <p v-if="live?.viewers_now" class="card-live">● 지금 방송 중 · 시청자 {{ live.viewers_now.toLocaleString() }}명</p>
      <p v-if="g.reason" class="lead">{{ g.reason }}</p>
      <slot name="action" />
    </div>
  </li>
</template>
