<script setup>
import { computed, ref, watch } from 'vue'

// 게임 이미지. 후보 주소를 차례로 시도하고, 다 없거나 깨지면 스팀에 대표 이미지를 물어보고 (art), 그래도 없으면 픽셀 대체 표지를 그린다.
// 바깥에서 준 class는 <img>나 대체 표지 중 보이는 쪽에 붙는다
const props = defineProps({ src: [String, Array], name: String, id: [Number, String], lazy: { type: Boolean, default: true } })
const list = computed(() => [props.src, props.id && `/api/v1/games/${props.id}/art/header`].flat().filter(Boolean))
const tries = ref(0)
watch(list, () => (tries.value = 0))
const url = computed(() => list.value[tries.value])

// 같은 게임은 늘 같은 색: app_id로 색상(hue)을 정한다
const hue = computed(() => [...String(props.id ?? props.name ?? '')].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7))

// 13×8 픽셀 게임패드
const PAD = ['...XXXXXXX...', '.XXXXXXXXXXX.', 'XX.XXXXXXX.XX', 'X...XXXXX.X.X', 'XX.XXXXXXX.XX', 'XXXXXXXXXXXXX', 'XXX.......XXX', 'XX.........XX']
const pad = PAD.flatMap((row, y) => [...row].map((c, x) => (c === 'X' ? `M${x} ${y}h1v1h-1z` : ''))).join('')
</script>

<template>
  <img v-if="url" :src="url" :alt="name || ''" :loading="lazy ? 'lazy' : 'eager'" @error="tries++" />
  <span v-else class="ph" :style="{ '--h': hue }" role="img" :aria-label="`${name || '게임'} (이미지 없음)`">
    <svg class="ph-pad" viewBox="0 0 13 8" shape-rendering="crispEdges" aria-hidden="true"><path :d="pad" /></svg>
    <b class="ph-name">{{ name || '이름 확인 중' }}</b>
  </span>
</template>
