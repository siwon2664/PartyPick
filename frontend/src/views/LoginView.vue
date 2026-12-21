<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { login, signup } from '../account'

// 아이디·비밀번호 로그인과 회원가입 (한 화면에서 바꿔 씀). 성공하면 계정 화면으로
const router = useRouter()
const mode = ref('login') // 'login' | 'signup'
const id = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await (mode.value === 'login' ? login : signup)(id.value, password.value)
    router.push(mode.value === 'signup' ? '/account' : '/party')
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
const swap = () => { mode.value = mode.value === 'login' ? 'signup' : 'login'; error.value = '' }
</script>

<template>
  <div class="login">
    <div class="win">
      <div class="win-bar"><span>{{ mode === 'login' ? '로그인' : '회원가입' }}</span></div>
      <form class="win-body" @submit.prevent="submit">
        <h2 class="ptitle">{{ mode === 'login' ? '다시 왔군요!' : '처음 오셨군요!' }}</h2>
        <p class="sub">{{ mode === 'login' ? '로그인하면 등록한 스팀 프로필이 추천 화면에 바로 들어가요.' : '가입한 뒤 스팀 프로필을 등록해 두면 추천할 때 다시 넣지 않아도 돼요.' }}</p>
        <label class="field">아이디 <input v-model="id" autocomplete="username" placeholder="영문·숫자·밑줄 3~30자" required /></label>
        <label class="field">비밀번호
          <input v-model="password" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            :placeholder="mode === 'login' ? '비밀번호' : '8자 이상, 숫자만은 안 돼요'" required />
        </label>
        <button class="primary" type="submit" :disabled="busy">{{ busy ? '잠시만요…' : mode === 'login' ? '▶ 로그인' : '▶ 가입하기' }}</button>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p class="hint">
          {{ mode === 'login' ? '계정이 없나요?' : '이미 계정이 있나요?' }}
          <button type="button" class="ghost" @click="swap">{{ mode === 'login' ? '회원가입' : '로그인' }}</button>
        </p>
      </form>
    </div>
  </div>
</template>
