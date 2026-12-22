<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { headerImg, num } from '../api'
import { login, signup } from '../account'
import AuthStage from '../components/AuthStage.vue'
import GameImg from '../components/GameImg.vue'
import Icon from '../components/Icon.vue'

// 아이디·비밀번호 로그인과 회원가입 (한 카드에서 바꿔 씀). 로그인하면 추천으로, 가입하면 스팀 프로필을 넣으러 계정 화면으로
const router = useRouter()
const mode = ref('login') // 'login' | 'signup'
const id = ref('')
const password = ref('')
const show = ref(false)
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
const setMode = (m) => { mode.value = m; error.value = '' }
</script>

<template>
  <AuthStage>
    <template #left="{ picks }">
      <span class="logo big" role="img" aria-label="PARTYPICK" />
      <h1>같이 할 게임,<br />다시 찾으러 왔군요.</h1>
      <p>스팀 프로필을 한 번 등록해 두면<br />다음부터는 친구 프로필만 넣고 바로 추천을 받아요.</p>
      <p class="auth-chips"><span>혼자 또는 2~8명</span><span>스팀 플레이 기록</span><span>AI 추천</span></p>
      <p v-if="picks[0]" class="kick2"><span>이번 주 많이 고른 게임</span> {{ picks[0].name }}</p>
    </template>

    <template #default="{ picks }">
      <h2>{{ mode === 'login' ? '다시 왔군요!' : '처음 오셨군요!' }}</h2>
      <p class="sub">{{ mode === 'login' ? '로그인하면 등록한 스팀 프로필이 추천 화면에 바로 들어가요.' : '가입한 뒤 스팀 프로필을 등록해 두면 추천할 때 다시 넣지 않아도 돼요.' }}</p>
      <div class="seg" role="group" aria-label="로그인 또는 회원가입">
        <button type="button" :aria-pressed="mode === 'login'" @click="setMode('login')">로그인</button>
        <button type="button" :aria-pressed="mode === 'signup'" @click="setMode('signup')">회원가입</button>
      </div>
      <form @submit.prevent="submit">
        <label class="inp"><Icon name="man" :size="20" /><span class="sr">아이디</span>
          <input v-model="id" autocomplete="username" placeholder="아이디 (영문·숫자·밑줄 3~30자)" required />
        </label>
        <label class="inp"><Icon name="lock" :size="20" /><span class="sr">비밀번호</span>
          <input v-model="password" :type="show ? 'text' : 'password'" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            :placeholder="mode === 'login' ? '비밀번호' : '비밀번호 (8자 이상, 숫자만은 안 돼요)'" required />
          <button type="button" class="eye" :aria-pressed="show" @click="show = !show">{{ show ? '숨기기' : '보기' }}</button>
        </label>
        <button class="go-btn" type="submit" :disabled="busy">{{ busy ? '잠시만요…' : mode === 'login' ? '로그인' : '가입하기' }}</button>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
      </form>
      <p class="alt">{{ mode === 'login' ? '계정이 없나요?' : '이미 계정이 있나요?' }}
        <button type="button" @click="setMode(mode === 'login' ? 'signup' : 'login')">{{ mode === 'login' ? '회원가입' : '로그인' }}</button>
      </p>
      <div v-if="picks.length" class="apk">
        <p class="h"><span>이번 주 파티픽에서 많이 고른 게임</span><RouterLink to="/party">추천 받기 →</RouterLink></p>
        <ul>
          <li v-for="g in picks.slice(0, 3)" :key="g.app_id">
            <RouterLink :to="`/games/${g.app_id}`">
              <GameImg :src="headerImg(g)" :name="g.name" :id="g.app_id" />
              <b>{{ g.name || '이름 확인 중' }}</b><small>{{ num(g.final_picks_7d) }}번 선택</small>
            </RouterLink>
          </li>
        </ul>
      </div>
    </template>
  </AuthStage>
</template>
