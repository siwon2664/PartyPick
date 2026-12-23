<script setup>
// 값이 바뀌면 옛 값은 위로 나가고 새 값이 아래에서 올라온다 (지금 뜨는 게임과 같은 효과).
// 바깥 줄에 --i (0, 1, 2…)를 주면 차례로 넘어가 물결처럼 보인다. 값이 그대로면 움직이지 않는다
// tick을 주면 값이 그대로여도 tick이 바뀔 때마다 한 번 넘어간다
defineProps({ text: { type: String, required: true }, tick: { type: Number, default: 0 } })
</script>

<template>
  <span class="roll"><Transition name="roll"><span :key="`${text}|${tick}`">{{ text }}</span></Transition></span>
</template>

<style>
.roll { display: inline-grid; overflow: hidden; vertical-align: bottom; }
.roll > * { grid-area: 1 / 1; }
.roll-enter-active, .roll-leave-active { transition: transform .45s cubic-bezier(.3, .7, .3, 1), opacity .45s; transition-delay: calc(var(--i, 0) * var(--step, .12s)); }
.roll-enter-from { transform: translateY(100%); opacity: 0; }
.roll-leave-to { transform: translateY(-100%); opacity: 0; }
</style>
