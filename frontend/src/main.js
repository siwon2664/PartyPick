import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import './style.css'
import App from './App.vue'
import PartyView from './views/PartyView.vue'
import MeView from './views/MeView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: PartyView },
    { path: '/me', component: MeView },
  ],
})

createApp(App).use(router).mount('#app')
