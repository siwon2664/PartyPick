<script setup>
defineProps({ label: String, title: String, tone: { type: String, default: '' } })
</script>

<template>
  <div class="phead">
    <div>
      <span class="plabel" :class="tone">{{ label }}</span>
      <h2 class="ptitle">{{ title }}</h2>
    </div>
    <p v-if="$slots.default" class="pdesc"><slot /></p>
  </div>
</template>
