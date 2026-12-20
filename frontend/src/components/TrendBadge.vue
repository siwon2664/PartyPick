<script setup>
defineProps({ trend: { type: Object, required: true } })
</script>

<template>
  <span v-if="trend.status === 'hot'" class="status hot">▲ 뜨는 중</span>
  <span v-else-if="trend.status === 'stream'" class="status">● 방송 급상승</span>
  <span v-if="trend.viewer_ratio != null" class="ratio">평소의 {{ trend.viewer_ratio.toFixed(1) }}배</span>
</template>
