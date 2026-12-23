import { ref } from 'vue'
import { get, post } from './api'

// 로그인한 계정 (모든 화면이 같이 씀). null = 로그인 안 함, undefined = 아직 모름
export const account = ref(undefined)

let loading = null
export function loadAccount() {
  loading ??= get('/api/v1/account')
    .then((d) => (account.value = d.user))
    .catch(() => (account.value = null))
  return loading
}

const set = (d) => (account.value = d.user)
export const signup = (username, password) => post('/api/v1/account/signup', { username, password }).then(set)
export const login = (username, password) => post('/api/v1/account/login', { username, password }).then(set)
export const logout = () => post('/api/v1/account/logout').then(set)
export const saveSteam = (steam_profile) => post('/api/v1/account/steam', { steam_profile }).then(set)
