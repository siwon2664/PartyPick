<script setup>
// label·tone은 예전 작은 라벨 (12/22에 화면에서 뺌). 쓰는 쪽이 그대로 넘겨도 되게 받아만 둔다
defineProps({ label: String, title: String, tone: { type: String, default: '' } })
</script>

<template>
  <div class="phead">
    <div>
      <h2 class="ptitle">{{ title }}</h2>
    </div>
    <p v-if="$slots.default" class="pdesc"><slot /></p>
  </div>
</template>
