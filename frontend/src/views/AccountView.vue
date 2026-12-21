<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { account, loadAccount, logout, saveSteam } from '../account'

// 내 계정: 스팀 프로필 등록 (추천 화면 첫 칸 '나'에 들어감)과 로그아웃
const router = useRouter()
const steam = ref('')
const msg = ref('')
const error = ref('')
const busy = ref(false)

loadAccount().then(() => account.value === null && router.replace('/login'))
watch(account, (a) => (steam.value = a?.steam_profile ?? ''), { immediate: true })

async function save() {
  busy.value = true
  ;[msg.value, error.value] = ['', '']
  try {
    await saveSteam(steam.value.trim())
    msg.value = steam.value.trim() ? '저장했어요. 추천 화면 첫 칸에 들어가요.' : '스팀 프로필을 지웠어요.'
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
async function out() {
  await logout()
  router.push('/')
}
</script>

<template>
  <div class="login">
    <div v-if="account" class="win">
      <div class="win-bar"><span>내 계정</span></div>
      <form class="win-body" @submit.prevent="save">
        <h2 class="ptitle">{{ account.username }}</h2>
        <label class="field">스팀 프로필
          <input v-model="steam" maxlength="200" placeholder="https://steamcommunity.com/id/이름 또는 스팀 ID" />
        </label>
        <p class="hint">프로필 공개 설정이 '공개'여야 보유 게임으로 추천할 수 있어요.</p>
        <button class="primary" type="submit" :disabled="busy">{{ busy ? '저장 중…' : '▶ 저장' }}</button>
        <p v-if="msg" class="notes" role="status">{{ msg }}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p class="hint"><RouterLink to="/party">추천 받으러 가기 →</RouterLink></p>
        <button type="button" class="ghost" @click="out">로그아웃</button>
      </form>
    </div>
    <p v-else class="sub">불러오는 중…</p>
  </div>
</template>
