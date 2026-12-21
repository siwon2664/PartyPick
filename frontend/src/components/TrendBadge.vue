<script setup>
defineProps({ trend: { type: Object, required: true } })
const NAMES = { hot: '뜨는 중', stream: '방송 급상승' }
</script>

<template>
  <span v-if="NAMES[trend.status]" class="tbadge" :class="trend.status">
    {{ NAMES[trend.status] }}<template v-if="trend.viewer_ratio != null"> · 평소의 {{ trend.viewer_ratio.toFixed(1) }}배</template>
  </span>
  <span v-else-if="trend.viewer_ratio != null" class="ratio">평소의 {{ trend.viewer_ratio.toFixed(1) }}배</span>
</template>
