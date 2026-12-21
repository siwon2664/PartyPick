<script setup>
import { ref } from 'vue'

// 껍데기만: 입력과 버튼은 있지만 아직 아무 데도 보내지 않는다
const id = ref('')
const password = ref('')
const notice = ref('')
const notReady = () => (notice.value = '로그인은 아직 준비 중이에요.')
</script>

<template>
  <div class="login">
    <div class="win">
      <div class="win-bar"><i /><i /><i /><span>로그인</span></div>
      <form class="win-body" @submit.prevent="notReady">
        <h2 class="ptitle">다시 왔군요!</h2>
        <p class="sub">로그인하면 파티와 추천 기록을 저장할 수 있어요.</p>
        <label class="field">아이디 <input v-model="id" autocomplete="username" placeholder="아이디" /></label>
        <label class="field">비밀번호 <input v-model="password" type="password" autocomplete="current-password" placeholder="비밀번호" /></label>
        <button class="primary" type="submit">▶ 로그인</button>
        <button type="button" class="steam-btn" @click="notReady">스팀으로 로그인</button>
        <p v-if="notice" class="notes" role="status">{{ notice }}</p>
        <p class="hint">계정이 없나요? <button type="button" class="ghost" @click="notReady">회원가입</button></p>
      </form>
    </div>
  </div>
</template>
