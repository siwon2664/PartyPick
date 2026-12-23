<script setup>
import { CHAT_LEVELS } from '../api'

// 분당 채팅 등급의 기준. 등급을 보여 주는 화면마다 한 줄로 붙인다
</script>

<template>
  <p class="chat-rule">
    분당 채팅 등급 (Twitch 방송 일부에서 센 1분 채팅 수):
    <span v-for="l in [...CHAT_LEVELS].reverse()" :key="l.cls" class="chat-item"><span class="lv" :class="l.cls">{{ l.label }}</span> {{ l.range }}</span>
  </p>
</template>
