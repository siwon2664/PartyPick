<script setup>
// 값이 바뀌면 옛 값은 위로 나가고 새 값이 아래에서 올라온다 (지금 뜨는 게임과 같은 효과).
// 바깥 줄에 --i (0, 1, 2…)를 주면 차례로 넘어가 물결처럼 보인다. 값이 그대로면 움직이지 않는다
defineProps({ text: { type: String, required: true } })
</script>

<template>
  <span class="roll"><Transition name="roll"><span :key="text">{{ text }}</span></Transition></span>
</template>
