<script setup>
import { computed } from 'vue'
import { crewNote, filterChips } from '../api'

// 오른쪽 상태 패널: 파티원 칸 막대 + 지금 걸린 조건 칩. 버튼은 slot으로 받는다
const props = defineProps({ title: String, filters: Object, count: Number, max: Number })
defineEmits(['add', 'fit'])
const chips = computed(() => filterChips(props.filters))
</script>

<template>
  <aside class="win hud-side">
    <div class="win-bar"><span>{{ title }}</span></div>
    <div class="win-body">
      <slot name="top" />
      <template v-if="max">
        <p class="mrow"><span>인원</span><b class="num">{{ count }} / {{ max }}</b></p>
        <span class="meter"><i v-for="n in max" :key="n" :class="{ on: n <= count }" /></span>
      </template>
      <p v-if="crewNote(filters.players, count)" class="notes" role="status">{{ crewNote(filters.players, count) }}
        <span class="note-btns"><button v-if="filters.players > count" type="button" class="ghost" @click="$emit('add')">+ 친구 추가</button>
        <button type="button" class="ghost" @click="$emit('fit')">{{ count }}명으로 맞추기</button></span></p>
      <p class="mrow"><span>조건</span><b class="num">{{ chips.length }}</b></p>
      <p class="tags">
        <span v-for="c in chips" :key="c" class="tag">{{ c }}</span>
        <span v-if="!chips.length" class="hint">아직 없어요. 비워 두면 전체에서 골라요.</span>
      </p>
      <slot />
    </div>
  </aside>
</template>
