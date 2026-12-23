<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get } from './api'
import { account, loadAccount, logout } from './account'
import VoteBar from './components/VoteBar.vue'

// 12/22 새 디자인: 머리줄은 화면 맨 위 이미지 배너 위에 겹치고, 오른쪽 '최근 소식' 칸은 뺐다 (RecentSide.vue는 남겨 둠)
const dark = ref(document.documentElement.dataset.theme !== 'light')
function toggleTheme() {
  dark.value = !dark.value
  document.documentElement.dataset.theme = localStorage.theme = dark.value ? 'dark' : 'light'
}

// 로그인한 계정 (서버 세션). 아이디 알약을 누르면 작은 메뉴 (최근 고른 게임·내 계정·로그아웃)
loadAccount()
const user = computed(() => account.value?.username ?? '')
const menuOpen = ref(false)
const menu = ref(null)
const route = useRoute()
const router = useRouter()
watch(() => route.fullPath, () => (menuOpen.value = false))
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
// 게임 상세는 급상승에서 들어오는 일이 많아 '급상승'에 밑줄을 둔다
const inTrends = computed(() => route.path.startsWith('/games/'))
const accountPage = computed(() => ['/login', '/account'].includes(route.path))
// 1분마다 새로 받는 화면 (홈·급상승·방송·동접·게임 상세)
const livePage = computed(() => ['/', '/trends', '/live', '/players'].includes(route.path) || route.path.startsWith('/games/'))
</script>

<template>
  <div class="smoke" aria-hidden="true" />
  <header class="gh">
    <div class="gh-in in">
      <RouterLink to="/" aria-label="파티픽 홈"><span class="logo" role="img" aria-label="PARTYPICK" /></RouterLink>
      <nav class="gnav" aria-label="메뉴">
        <RouterLink to="/">홈</RouterLink>
        <RouterLink to="/party">추천</RouterLink>
        <RouterLink to="/trends" :class="{ on: inTrends }">급상승</RouterLink>
        <RouterLink to="/live">방송</RouterLink>
        <RouterLink to="/players">동접</RouterLink>
        <span class="gh-act">
          <button class="theme-btn" type="button" :aria-pressed="!dark" @click="toggleTheme">{{ dark ? '밝게' : '어둡게' }}</button>
          <span v-if="user" ref="menu" class="me-wrap">
            <button type="button" class="pill-log me" :aria-expanded="menuOpen" aria-haspopup="menu" @click="menuOpen = !menuOpen">
              {{ user }}<span aria-hidden="true">{{ menuOpen ? '▴' : '▾' }}</span>
            </button>
            <span v-if="menuOpen" class="pmenu" role="menu">
              <span class="pm-who"><b>{{ user }}</b><small>{{ account.steam_profile ? '스팀 프로필 등록됨' : '스팀 프로필 미등록' }}</small></span>
              <span class="pm-picks">
                <small>최근 고른 게임</small>
                <span v-if="picks && !picks.length" class="pm-none">아직 없어요. 추천에서 "이 게임으로 할게요"를 눌러 보세요.</span>
                <RouterLink v-for="p in picks || []" :key="p.app_id" role="menuitem" :to="`/games/${p.app_id}`" class="pm-pick clip">{{ p.name || `게임 ${p.app_id}` }}</RouterLink>
              </span>
              <RouterLink role="menuitem" to="/account">내 계정</RouterLink>
              <RouterLink role="menuitem" to="/saved">저장한 결과</RouterLink>
              <RouterLink role="menuitem" to="/party">내 계정으로 추천 받기</RouterLink>
              <button type="button" role="menuitem" @click="signOut">로그아웃</button>
            </span>
          </span>
          <span v-else-if="account === undefined" />
          <RouterLink v-else class="pill-log" :class="{ me: route.path === '/login' }" to="/login">로그인</RouterLink>
        </span>
      </nav>
    </div>
  </header>

  <main class="page"><RouterView /></main>

  <VoteBar />

  <footer class="gf">
    <div class="in">
      <span class="logo" role="img" aria-label="PARTYPICK" />
      <span>SSAFY 관통 프로젝트 · 데이터: Steam, Twitch, 치지직, SOOP</span>
      <span>{{ accountPage ? '아이디와 비밀번호만 받아요' : livePage ? '1분마다 새로 고쳐요' : '' }}</span>
    </div>
  </footer>
</template>
