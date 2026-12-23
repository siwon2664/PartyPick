<script setup>
import { computed } from 'vue'
import { crewNote, filterChips } from '../api'

// 오른쪽 보라 상태 칸: 파티원 칸 막대 + 지금 걸린 조건 칩. 추천 버튼은 slot으로 받는다
const props = defineProps({ title: String, filters: Object, count: Number, max: Number })
defineEmits(['add', 'fit'])
const chips = computed(() => filterChips(props.filters))
</script>

<template>
  <aside class="hud">
    <h3>{{ title }}</h3>
    <slot name="top" />
    <template v-if="max">
      <p class="mr"><span>인원</span><b class="num">{{ count }} / {{ max }}</b></p>
      <span class="meter" aria-hidden="true"><i v-for="n in max" :key="n" :class="{ on: n <= count }" /></span>
    </template>
    <p v-if="crewNote(filters.players, count)" class="crew" role="status">{{ crewNote(filters.players, count) }}<br />
      <button v-if="filters.players > count" type="button" @click="$emit('add')">+ 친구 추가</button>
      <button type="button" @click="$emit('fit')">{{ count }}명으로 맞추기</button></p>
    <p class="mr"><span>조건</span><b class="num">{{ chips.length }}</b></p>
    <p class="hc">
      <span v-for="c in chips" :key="c">{{ c }}</span>
      <small v-if="!chips.length">아직 없어요. 비워 두면 전체에서 골라요.</small>
    </p>
    <slot />
  </aside>
</template>
