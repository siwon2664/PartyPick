<script setup>
import { ref } from 'vue'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}
</script>

<template>
  <div class="wrap">
    <header>
      <div>
        <h1>파티<span>픽</span></h1>
        <p class="sub">다 같이, 또는 혼자서 할 게임을 지금 흐름에 맞춰 찾아 드려요</p>
      </div>
      <div class="lg">
        <span class="lg-ai">AI 추천</span>
        <span class="lg-rt"><i class="ld" />실시간</span>
        <button class="theme-btn" :aria-pressed="dark" @click="toggleTheme">{{ dark ? '☀ 밝게' : '☾ 어둡게' }}</button>
      </div>
    </header>
    <nav class="gnav" aria-label="메뉴">
      <RouterLink to="/">홈</RouterLink>
      <RouterLink to="/party">파티 추천</RouterLink>
      <RouterLink to="/me">내 추천</RouterLink>
      <RouterLink to="/trends">트렌드</RouterLink>
    </nav>
    <RouterView />
  </div>
</template>
