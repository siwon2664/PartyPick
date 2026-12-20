import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import './style.css'
import App from './App.vue'
import HomeView from './views/HomeView.vue'
import TrendsView from './views/TrendsView.vue'
import PartyView from './views/PartyView.vue'
import MeView from './views/MeView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: HomeView },
    { path: '/party', component: PartyView },
    { path: '/trends', component: TrendsView },
    { path: '/me', component: MeView },
  ],
})

createApp(App).use(router).mount('#app')
