import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import './style.css'
import App from './App.vue'
import tilt from './tilt'
import HomeView from './views/HomeView.vue'
import TrendsView from './views/TrendsView.vue'
import PartyView from './views/PartyView.vue'
import LoginView from './views/LoginView.vue'

// 밝은/어두운 테마: 고른 값이 있으면 그걸, 없으면 기기 설정을 따른다
document.documentElement.dataset.theme =
  localStorage.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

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
    { path: '/login', component: LoginView },
    { path: '/account', component: () => import('./views/AccountView.vue') },
    { path: '/me', redirect: '/party' }, // 예전 '내 추천' 주소. 추천 화면이 하나로 합쳐졌다
  ],
})

createApp(App).use(router).directive('tilt', tilt).mount('#app')
