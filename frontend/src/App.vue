<script setup>
import { ref } from 'vue'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}

// 사이드바 접기 (아이콘만 남김). 고른 값은 다음에 들어와도 유지
const folded = ref(localStorage.sidebar === 'folded')
function toggleFold() {
  folded.value = !folded.value
  localStorage.sidebar = folded.value ? 'folded' : 'open'
}
</script>

<template>
  <div class="shell" :class="{ folded }">
    <aside class="sidebar">
      <div class="sb-top">
        <RouterLink to="/" class="brand"><i class="mark" /><span class="sb-text">파티픽</span></RouterLink>
        <button class="sb-fold" :aria-label="folded ? '사이드바 펴기' : '사이드바 접기'" :aria-expanded="!folded" @click="toggleFold">{{ folded ? '»' : '«' }}</button>
      </div>
      <RouterLink class="search sb-cta" to="/party" title="게임 찾기">▶<span class="sb-text"> 게임 찾기</span></RouterLink>
      <nav class="sb-nav" aria-label="메뉴">
        <RouterLink to="/" title="홈"><span class="ico" aria-hidden="true">⌂</span><span class="sb-text">홈</span></RouterLink>
        <RouterLink to="/party" title="추천"><span class="ico" aria-hidden="true">★</span><span class="sb-text">추천</span></RouterLink>
        <RouterLink to="/trends" title="트렌드"><span class="ico" aria-hidden="true">↗</span><span class="sb-text">트렌드</span></RouterLink>
      </nav>
      <div class="sb-bottom">
        <button class="sb-item" :aria-pressed="dark" :title="dark ? '밝게' : '어둡게'" @click="toggleTheme">
          <span class="ico" aria-hidden="true">{{ dark ? '☀' : '☾' }}</span><span class="sb-text">{{ dark ? '밝게' : '어둡게' }}</span>
        </button>
        <RouterLink class="sb-item" to="/login" title="로그인"><span class="ico" aria-hidden="true">☺</span><span class="sb-text">로그인</span></RouterLink>
      </div>
    </aside>

    <div class="main-col">
      <main class="wrap">
        <RouterView />
      </main>
      <footer class="foot">
        <span>■ 파티픽 · SSAFY 관통 프로젝트</span>
        <span>데이터: Steam · Twitch · 치지직 · SOOP</span>
      </footer>
    </div>
  </div>
</template>
