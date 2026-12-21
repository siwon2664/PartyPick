<script setup>
import { ref } from 'vue'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}
</script>

<template>
  <header class="topbar">
    <div class="topbar-in">
      <RouterLink to="/" class="brand"><i class="mark" />파티픽</RouterLink>
      <nav class="gnav" aria-label="메뉴">
        <RouterLink to="/">홈</RouterLink>
        <RouterLink to="/party">추천</RouterLink>
        <RouterLink to="/trends">트렌드</RouterLink>
      </nav>
      <div class="top-act">
        <button class="theme-btn" :aria-pressed="dark" @click="toggleTheme">{{ dark ? '☀ 밝게' : '☾ 어둡게' }}</button>
        <RouterLink class="btn2 sm" to="/login">로그인</RouterLink>
        <RouterLink class="search sm" to="/party">게임 찾기</RouterLink>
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
