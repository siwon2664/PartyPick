<script setup>
import { computed, ref } from 'vue'
import { account, loadAccount } from './account'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}

// 로그인한 계정 (서버 세션). 이름 끝 두 글자를 동그라미에 보여 주고, 누르면 내 계정 화면
loadAccount()
const user = computed(() => account.value?.username ?? '')
</script>

<template>
  <header class="topbar">
    <div class="topbar-in">
      <RouterLink to="/" class="brand"><i class="mark" />파티픽</RouterLink>
      <nav class="gnav" aria-label="메뉴">
        <RouterLink to="/">홈</RouterLink>
        <RouterLink to="/party">추천</RouterLink>
        <RouterLink to="/trends">급상승</RouterLink>
        <RouterLink to="/live">방송</RouterLink>
        <RouterLink to="/players">동접</RouterLink>
      </nav>
      <div class="top-act">
        <button class="theme-btn" :aria-pressed="dark" @click="toggleTheme">{{ dark ? '☀ 밝게' : '☾ 어둡게' }}</button>
        <RouterLink v-if="user" class="profile" to="/account" :aria-label="`${user} 계정`">
          <span class="avatar" aria-hidden="true">{{ user.slice(-2) }}</span><span class="caret" aria-hidden="true">▾</span>
        </RouterLink>
        <span v-else-if="account === undefined" />
        <RouterLink v-else class="btn2 sm" to="/login">로그인</RouterLink>
      </div>
    </div>
  </header>
  <main class="wrap">
    <RouterView />
  </main>
  <footer class="foot">
    <span>■ 파티픽 · SSAFY 관통 프로젝트</span>
    <span>데이터: Steam · Twitch · 치지직 · SOOP</span>
  </footer>
</template>
