<script setup>
import { computed } from 'vue'
import { won } from '../api'

// 오른쪽 보라 상태 칸: 파티원 칸 막대 + 지금 걸린 조건 칩. 추천 버튼은 slot으로 받는다
const props = defineProps({ title: String, filters: Object, count: Number, max: Number })
const split = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)
const chips = computed(() => {
  const f = props.filters
  return [
    f.players && `${f.players}인`,
    f.max_price != null && f.max_price !== '' && `${won(f.max_price)} 이하`,
    f.free_only && '무료만',
    f.korean && '한국어',
    ...split(f.tags).map((t) => `+${t}`),
    ...split(f.exclude_tags).map((t) => `−${t}`),
  ].filter(Boolean)
})
</script>

<template>
  <aside class="hud">
    <h3>{{ title }}</h3>
    <template v-if="max">
      <p class="mr"><span>인원</span><b class="num">{{ count }} / {{ max }}</b></p>
      <span class="meter" aria-hidden="true"><i v-for="n in max" :key="n" :class="{ on: n <= count }" /></span>
    </template>
    <p class="mr"><span>조건</span><b class="num">{{ chips.length }}</b></p>
    <p class="hc">
      <span v-for="c in chips" :key="c">{{ c }}</span>
      <small v-if="!chips.length">아직 없어요. 비워 두면 전체에서 골라요.</small>
    </p>
    <slot />
  </aside>
</template>
