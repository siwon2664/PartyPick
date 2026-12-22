<script setup>
import RecentSide from './components/RecentSide.vue'
import VoteBar from './components/VoteBar.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get } from './api'
import { account, loadAccount, logout } from './account'

const dark = ref(document.documentElement.dataset.theme === 'dark')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}

// 로그인한 계정 (서버 세션). 이름 끝 두 글자를 동그라미에 보여 주고, 누르면 작은 메뉴 (내 계정·로그아웃)
loadAccount()
const user = computed(() => account.value?.username ?? '')
const menuOpen = ref(false)
const menu = ref(null)
const route = useRoute()
const router = useRouter()
watch(() => route.fullPath, () => (menuOpen.value = false))
// 12/22 시험: 메뉴를 열 때마다 최근 고른 게임 (로그인한 채로 '이 게임으로 할게요'를 누른 것)
const picks = ref(null)
watch(menuOpen, (open) => { if (open) get('/api/v1/account/picks').then((r) => (picks.value = r.data)).catch(() => (picks.value = [])) })
const closeOutside = (e) => { if (menuOpen.value && !menu.value?.contains(e.target)) menuOpen.value = false }
const closeOnEsc = (e) => { if (e.key === 'Escape') menuOpen.value = false }
onMounted(() => { document.addEventListener('click', closeOutside); document.addEventListener('keydown', closeOnEsc) })
onBeforeUnmount(() => { document.removeEventListener('click', closeOutside); document.removeEventListener('keydown', closeOnEsc) })
async function signOut() {
  menuOpen.value = false
  await logout()
  router.push('/')
}
</script>

<template>
  <header class="topbar">
    <div class="topbar-in">
      <RouterLink to="/" class="brand"><img class="mark" src="/icon.svg?v=6" alt="" />파티픽</RouterLink>
      <nav class="gnav" aria-label="메뉴">
        <RouterLink to="/">홈</RouterLink>
        <RouterLink to="/party">추천</RouterLink>
        <RouterLink to="/trends">급상승</RouterLink>
        <RouterLink to="/live">방송</RouterLink>
        <RouterLink to="/players">동접</RouterLink>
      </nav>
      <div class="top-act">
        <button class="theme-btn" :aria-pressed="dark" @click="toggleTheme">{{ dark ? '☀ 밝게' : '☾ 어둡게' }}</button>
        <div v-if="user" ref="menu" class="profile-wrap">
          <button type="button" class="profile" :aria-expanded="menuOpen" aria-haspopup="menu" :aria-label="`${user} 계정 메뉴`" @click="menuOpen = !menuOpen">
            <span class="avatar" aria-hidden="true">{{ user.slice(-2) }}</span><span class="caret" aria-hidden="true">{{ menuOpen ? '▴' : '▾' }}</span>
          </button>
          <div v-if="menuOpen" class="pmenu" role="menu">
            <p class="pm-who"><b>{{ user }}</b><small>{{ account.steam_profile ? '스팀 프로필 등록됨' : '스팀 프로필 미등록' }}</small></p>
            <div class="pm-picks">
              <small>최근 고른 게임</small>
              <p v-if="picks && !picks.length" class="pm-none">아직 없어요. 추천에서 "이 게임으로 할게요"를 눌러 보세요.</p>
              <RouterLink v-for="p in picks || []" :key="p.app_id" role="menuitem" :to="`/games/${p.app_id}`" class="pm-pick">{{ p.name || `게임 ${p.app_id}` }}</RouterLink>
            </div>
            <RouterLink role="menuitem" to="/account">{{ account.steam_profile ? '스팀 프로필 바꾸기' : '스팀 프로필 등록' }}</RouterLink>
            <RouterLink role="menuitem" to="/party">내 계정으로 추천 받기</RouterLink>
            <button type="button" role="menuitem" @click="signOut">로그아웃</button>
          </div>
        </div>
        <span v-else-if="account === undefined" />
        <RouterLink v-else class="btn2 sm" to="/login">로그인</RouterLink>
      </div>
    </div>
  </header>
  <VoteBar />
  <main class="wrap with-side">
    <div class="page"><RouterView /></div>
    <RecentSide />
  </main>
  <footer class="foot">
    <span>■ 파티픽 · SSAFY 관통 프로젝트</span>
    <span>데이터: Steam · Twitch · 치지직 · SOOP</span>
  </footer>
</template>
