<script setup>
import { computed, ref } from 'vue'
import { num } from '../api'

// 선 하나짜리 추이 그래프. 값이 null인 칸(수집 전·멈춤)은 0으로 치지 않는다.
// 빈칸이 4칸 이하면 앞뒤 값을 그대로 잇고, 그보다 길게 비면 끊는다 (12/22).
// 5분 이상 칸 (1일·7일)은 1시간까지는 잇는다: 동접을 1시간마다 모으는 게임이 끊겨 보이지 않게.
// 1시간 = 4분, 1일 = 1시간, 7일 = 80분까지 잇는다
const props = defineProps({
  points: { type: Array, required: true },   // [{ at, value }]
  label: { type: String, default: '' },
  mini: Boolean,
  tone: { type: String, default: '' },   // 12/22 새 디자인: '' 보라 · 'sky' 파랑 · 'gold' 금색 (가격, 면 없이 선만)
  unit: { type: String, default: '' },   // 제목 오른쪽 큰 값 (마지막 값) 뒤에 붙는 단위. 비우면 큰 값을 쓰지 않는다
})
const hover = ref(null)

const max = computed(() => Math.max(1, ...props.points.map((p) => p.value ?? 0)))
const x = (i) => (i / Math.max(props.points.length - 1, 1)) * 100
const y = (v) => 100 - (v / max.value) * 100
const slotMs = computed(() => (props.points.length > 1 ? Date.parse(props.points[1].at) - Date.parse(props.points[0].at) : 0))
const gapMax = computed(() => {
  const slot = slotMs.value
  return slot >= 5 * 60e3 ? Math.max(4, Math.floor((60 * 60e3) / slot)) : 4
})
const runs = computed(() => {
  const out = []
  let last = null   // 앞의 값이 있던 칸
  props.points.forEach((p, i) => {
    if (p.value == null) return
    if (last == null || i - last - 1 > gapMax.value) out.push([])
    out.at(-1).push([x(i), y(p.value)])
    last = i
  })
  return out
})
const known = computed(() => props.points.some((p) => p.value != null))
// 선 아래 면: 이어진 구간마다 바닥까지 닫은 다각형
const areas = computed(() => runs.value.filter((r) => r.length > 1).map((r) => [`${r[0][0]},100`, ...r, `${r.at(-1)[0]},100`].join(' ')))
const lastValue = computed(() => [...props.points].reverse().find((p) => p.value != null)?.value)
// 아래 날짜는 처음·끝과 그 사이 둘 (4칸)
const ticks = computed(() => {
  const n = props.points.length
  if (n < 2) return []
  return [0, 1 / 3, 2 / 3, 1].map((f) => Math.round(f * (n - 1))).filter((i, k, a) => a.indexOf(i) === k)
})
// 시각이면 14:05, 날짜면 12/19. 여러 날에 걸친 시각 (7일·30일)이면 12/19 14:00
const md = (at) => `${+at.slice(5, 7)}/${+at.slice(8, 10)}`
const multiDay = computed(() => props.points.length > 1 && props.points[0].at.slice(0, 10) !== props.points.at(-1).at.slice(0, 10))
const when = (at) => (at.length <= 10 ? md(at) : multiDay.value ? `${md(at)} ${at.slice(11, 16)}` : at.slice(11, 16))
const at = computed(() => (hover.value == null ? null : props.points[hover.value]))

function move(e) {
  const box = e.currentTarget.getBoundingClientRect()
  const i = Math.round(((e.clientX - box.left) / box.width) * (props.points.length - 1))
  hover.value = Math.min(Math.max(i, 0), props.points.length - 1)
}
function step(d) {
  const i = hover.value ?? props.points.length - 1
  hover.value = Math.min(Math.max(i + d, 0), props.points.length - 1)
}
</script>

<template>
  <svg v-if="mini" class="spark" viewBox="0 -5 100 110" preserveAspectRatio="none" aria-hidden="true">
    <polyline v-for="(r, i) in runs" :key="i" :points="r.join(' ')" />
  </svg>
  <figure v-else class="chart" :class="tone">
    <figcaption><span>{{ label }}</span><b v-if="unit && lastValue != null" class="num">{{ num(lastValue) }}{{ unit }}</b></figcaption>
    <p v-if="!known" class="sub">아직 모은 값이 없어요.</p>
    <template v-else>
      <div class="plot" tabindex="0" role="img" :aria-label="`${label} 추이. 최고 ${num(max)}. 좌우 화살표로 값을 볼 수 있어요`"
        @pointermove="move" @pointerleave="hover = null" @blur="hover = null"
        @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <polygon v-for="(a, i) in areas" :key="`a${i}`" :points="a" />
          <polyline v-for="(r, i) in runs" :key="i" :points="r.join(' ')" />
        </svg>
        <!-- 혼자 떨어진 값은 선이 안 그려져서 점으로 보여 준다 -->
        <template v-for="(r, i) in runs" :key="i">
          <i v-if="r.length === 1" class="dot" :style="{ left: `${r[0][0]}%`, top: `${r[0][1]}%` }" />
        </template>
        <template v-if="at">
          <i class="cross" :style="{ left: `${x(hover)}%` }" />
          <i v-if="at.value != null" class="dot" :style="{ left: `${x(hover)}%`, top: `${y(at.value)}%` }" />
          <span class="tip" :class="{ flip: x(hover) > 50 }" :style="{ left: `${x(hover)}%` }" role="status">
            <b>{{ at.value == null ? '값 없음' : num(at.value) }}</b> {{ when(at.at) }}
          </span>
        </template>
      </div>
      <div class="xaxis"><span v-for="(i, k) in ticks" :key="i">{{ when(points[i].at) }}{{ k === ticks.length - 1 ? ' 지금' : '' }}</span></div>
      <details>
        <summary>표로 보기</summary>
        <div class="scroll">
          <table>
            <tbody><tr v-for="p in points" :key="p.at"><th scope="row">{{ when(p.at) }}</th><td>{{ num(p.value) }}</td></tr></tbody>
          </table>
        </div>
      </details>
    </template>
  </figure>
</template>
