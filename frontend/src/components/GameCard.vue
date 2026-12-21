<script setup>
import GameImg from './GameImg.vue'

const { game: g } = defineProps({ game: { type: Object, required: true } })
const price = g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`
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
        <span><b>{{ price }}</b></span>
        <span>{{ g.max_players ? `최대 ${g.max_players}인` : '인원 정보 없음' }}</span>
        <span v-if="g.korean">한국어</span>
      </p>
      <p v-if="g.tags?.length" class="tags"><span v-for="t in g.tags" :key="t" class="tag">{{ t }}</span></p>
      <p v-if="g.reason" class="lead">{{ g.reason }}</p>
      <slot name="action" />
    </div>
  </li>
</template>
