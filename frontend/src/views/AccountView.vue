<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { account, loadAccount, logout, saveSteam } from '../account'
import AuthStage from '../components/AuthStage.vue'
import Icon from '../components/Icon.vue'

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
  <AuthStage>
    <template #left>
      <p class="hi">내 계정</p>
      <h1>{{ account ? `${account.username}님,` : '' }}<br v-if="account" />반가워요.</h1>
      <p>스팀 프로필을 등록해 두면 추천 화면 첫 칸에 내가 바로 들어가요.<br />혼자라면 바로, 친구와 함께라면 친구 프로필만 더 넣으면 돼요.</p>
      <p class="auth-chips"><span>혼자 또는 2~8명</span><span>스팀 플레이 기록</span><span>AI 추천</span></p>
    </template>

    <template v-if="account">
      <h2>내 계정</h2>
      <p class="sub">스팀 프로필을 등록하거나 바꿀 수 있어요.</p>
      <div class="acc-who"><span class="av" aria-hidden="true">{{ account.username.slice(0, 1).toUpperCase() }}</span><span><small>아이디</small><b>{{ account.username }}</b></span></div>
      <form @submit.prevent="save">
        <label class="lb" for="steam-in">스팀 프로필</label>
        <div class="inp"><Icon name="globe" :size="20" />
          <input id="steam-in" v-model="steam" maxlength="200" placeholder="steamcommunity.com/id/이름 또는 스팀 ID" />
          <button v-if="steam" type="button" class="eye" @click="steam = ''">지우기</button>
        </div>
        <p class="acc-hint">프로필 공개 설정이 '공개'여야 보유 게임으로 추천할 수 있어요.</p>
        <button class="go-btn" type="submit" :disabled="busy">{{ busy ? '저장 중…' : '저장' }}</button>
        <p v-if="msg" class="acc-ok" role="status">✓ {{ msg }}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
      </form>
      <div class="acc-acts"><RouterLink class="acc-go" to="/party">추천 받으러 가기 →</RouterLink><button type="button" class="out" @click="out">로그아웃</button></div>
    </template>
    <p v-else class="sub">불러오는 중…</p>
  </AuthStage>
</template>

<style>
.acc-who { display: flex; align-items: center; gap: 14px; margin-top: 24px; padding: 14px 18px; border-radius: 18px; background: rgb(var(--bg-rgb) / .6); border: 1px solid var(--chip); }
.acc-who .av { width: 44px; height: 44px; border-radius: 50%; background: linear-gradient(135deg, #7A2BEA, #C79BFF); color: #fff; display: flex; align-items: center; justify-content: center; font: 700 18px var(--font); }
.acc-who small { display: block; font-size: 12.5px; color: var(--muted); }
.acc-who b { font: 700 18px var(--font); }
.auth-card .lb { display: block; margin-top: 22px; font-weight: 500; font-size: 14px; color: var(--soft); }
.auth-card .lb + .inp { margin-top: 8px; }
.acc-hint { margin-top: 10px; font-size: 13px; color: var(--muted); }
.acc-ok { margin-top: 14px; text-align: center; font-size: 14px; color: var(--green-ink); font-weight: 500; }
.acc-acts { display: flex; justify-content: space-between; align-items: center; margin-top: 22px; padding-top: 18px; border-top: 1px solid var(--line); }
.acc-acts .acc-go { font-weight: 500; color: var(--violet-ink); }
.acc-acts .out { font-size: 14px; color: var(--muted); border: 1px solid var(--line2); background: none; border-radius: 30px; padding: 7px 18px; }
.acc-acts .out:hover { color: var(--ink); }
</style>
