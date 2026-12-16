<script setup>
const { game: g } = defineProps({ game: { type: Object, required: true } })
const price = g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`
</script>

<template>
  <li class="game">
    <a :href="`https://store.steampowered.com/app/${g.app_id}`" target="_blank" rel="noopener">
      <img :src="g.header_image" :alt="g.name" loading="lazy" />
    </a>
    <div>
      <h3><slot name="badge" />{{ g.name }}</h3>
      <p class="meta">
        {{ price }} · {{ g.max_players ? `최대 ${g.max_players}인` : '인원 정보 없음' }}{{ g.korean ? ' · 한국어' : '' }}
      </p>
      <p class="tags"><span v-for="t in g.tags" :key="t">{{ t }}</span></p>
      <p v-if="g.reason" class="reason">{{ g.reason }}</p>
    </div>
  </li>
</template>
