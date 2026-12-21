<script setup>
import { computed } from 'vue'
const props = defineProps({ trend: { type: Object, required: true } })
const NAMES = { hot: '뜨는 중', stream: '방송 급상승', players: '동접 급상승' }
// 급상승은 상태를 정한 신호의 배율(rise_ratio). 시청자 순·동접 순처럼 그게 없으면 시청자 배율
const ratio = computed(() => props.trend.rise_ratio ?? props.trend.viewer_ratio)
// 동접 급상승은 어제 같은 시각과 비교할 때가 있다 (rise_basis)
const basis = computed(() => (props.trend.rise_ratio != null && props.trend.rise_basis === 'yesterday' ? '어제 이 시간의' : '평소의'))
</script>

<template>
  <span v-if="NAMES[trend.status]" class="tbadge" :class="trend.status">
    {{ NAMES[trend.status] }}<template v-if="ratio != null"> · {{ basis }} {{ ratio.toFixed(1) }}배</template>
  </span>
  <span v-else-if="ratio != null" class="ratio">{{ basis }} {{ ratio.toFixed(1) }}배</span>
</template>
