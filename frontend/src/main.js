import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import './style.css'
import App from './App.vue'
import tilt from './tilt'
import HomeView from './views/HomeView.vue'
import TrendsView from './views/TrendsView.vue'
import PartyView from './views/PartyView.vue'
import LoginView from './views/LoginView.vue'

// 밝은/어두운 테마: 고른 값이 있으면 그걸, 없으면 어두운 쪽 (12/22 새 디자인은 어두운 쪽이 기본)
document.documentElement.dataset.theme = localStorage.theme || 'dark'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: HomeView },
    { path: '/party', component: PartyView },
    { path: '/trends', component: TrendsView },
    { path: '/live', component: () => import('./views/LiveView.vue') },
    { path: '/players', component: () => import('./views/PlayersView.vue') },
    { path: '/ranking', redirect: '/players' }, // 잠깐 있던 랭킹 주소
    { path: '/games/:id(\\d+)', component: () => import('./views/GameView.vue') },
    { path: '/vote/:token', component: () => import('./views/VoteView.vue') },
    { path: '/login', component: LoginView },
    { path: '/account', component: () => import('./views/AccountView.vue') },
    { path: '/saved', component: () => import('./views/SavedView.vue') }, // 12/23: 저장한 결과 (내 아이디 메뉴에서). 홈에서는 뺐다
    { path: '/:rest(.*)*', component: () => import('./views/NotFoundView.vue') },
    { path: '/me', redirect: '/party' }, // 예전 '내 추천' 주소. 추천 화면이 하나로 합쳐졌다
  ],
  // 다른 화면으로 가면 맨 위에서 시작한다 (아래쪽 게임을 눌러도 상세가 중간부터 보이지 않게).
  // 뒤로 가기는 보던 자리로, 같은 화면에서 주소 뒤 값(?…)만 바뀌면 그대로 둔다
  scrollBehavior(to, from, saved) {
    if (saved) return saved
    if (to.path === from.path) return false
    if (to.path === '/live' && to.query.game) return false // 방송 화면이 고른 게임의 방송 칸으로 직접 내려간다
    return { top: 0 }
  },
})

// 새로 빌드하면 예전 화면 조각 파일이 지워진다. 열어 둔 창이 없는 조각을 부르면 그 주소로 새로고침해서 새 화면을 받는다.
// 같은 주소에서 계속 실패하면 (서버 문제) 한 번만 새로고침하고 멈춘다
const reloadTo = (path) => {
  if (sessionStorage.reloadedFor === path) return
  sessionStorage.reloadedFor = path
  location.assign(path)
}
router.onError((err, to) => {
  if (/dynamically imported module|Importing a module script failed|error loading dynamically/i.test(err?.message || '')) reloadTo(to.fullPath)
})
router.afterEach(() => sessionStorage.removeItem('reloadedFor'))

createApp(App).use(router).directive('tilt', tilt).mount('#app')
