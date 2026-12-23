<script setup>
import { computed } from 'vue'
import { heroImg, useLive } from '../api'
import GameImg from './GameImg.vue'

// 로그인·내 계정 화면이 같이 쓰는 바탕 (12/22 새 디자인): 왼쪽에 이번 주 많이 고른 게임 그림과 인사, 오른쪽에 유리 카드.
// 그림은 홈 API의 '많이 고른 게임' 1위. 없으면 지금 뜨는 게임 1위
const { data } = useLive(() => '/api/v1/home')
const picks = computed(() => data.value?.data.picks || [])
const banner = computed(() => picks.value[0] || data.value?.data.trending?.[0])
defineExpose({ picks })
</script>

<template>
  <section class="auth">
    <div class="auth-bg"><GameImg v-if="banner" :key="banner.app_id" :src="heroImg(banner)" :name="banner.name" :id="banner.app_id" :lazy="false" /></div>
    <svg class="auth-waves" viewBox="0 0 1440 900" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0,640 C320,560 600,690 900,600 C1160,520 1320,560 1440,540" fill="none" stroke="#9A55FF40" stroke-width="1.5" />
      <path d="M0,680 C340,610 620,720 920,640 C1180,570 1330,600 1440,585" fill="none" stroke="#9A55FF22" stroke-width="1.2" />
    </svg>
    <div class="auth-in in">
      <div class="auth-left"><slot name="left" :picks="picks" :banner="banner" /></div>
      <div class="auth-card"><slot :picks="picks" /></div>
    </div>
  </section>
</template>

<style>
.auth { position: relative; min-height: 900px; overflow: hidden; }
.auth-bg { position: absolute; left: 0; top: 0; width: 74%; height: 100%; }
.auth-bg img, .auth-bg .ph { width: 100%; height: 100%; object-fit: cover; object-position: 30% 30%; }
.auth-bg::after { content: ''; position: absolute; inset: 0; background: linear-gradient(90deg, rgb(var(--bg-rgb) / .88) 0%, rgb(var(--bg-rgb) / .72) 46%, rgb(var(--bg-rgb) / .9) 78%, var(--bg) 100%),
  linear-gradient(0deg, var(--bg) 4%, transparent 40%), linear-gradient(180deg, rgb(var(--bg-rgb) / .9) 3%, transparent 24%); }
.auth-waves { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.auth-in { position: relative; z-index: 2; display: grid; grid-template-columns: minmax(0, 520px) 470px; justify-content: space-between; gap: 40px; padding: 118px 0 80px; }
.auth-left { padding-top: 117px; }
.auth-left .big { display: block; width: min(563px, 100%); height: auto; aspect-ratio: 1411 / 130; }
.auth-left h1 { font: 700 40px/1.3 var(--font); letter-spacing: -.02em; margin-top: 34px; }
.auth-left .hi + h1 { margin-top: 12px; font-size: 46px; }
.auth-left p { margin-top: 14px; font-size: 16.5px; color: var(--soft); line-height: 1.7; }
.auth-left .hi { margin: 0; font-weight: 500; color: var(--violet-ink); font-size: 15px; }
.auth-left .kick2 { margin-top: 60px; font-size: 13px; color: var(--muted); }
.auth-left .kick2 span { background: var(--red); color: #fff; font-weight: 500; padding: 2px 8px; border-radius: 6px; margin-right: 6px; }
.auth-chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 26px !important; }
.auth-chips span { background: var(--chip); border: 1px solid var(--chip); border-radius: 30px; padding: 6px 16px; font-size: 14px; font-weight: 500; color: var(--ink); }
.auth-card { align-self: start; border-radius: 30px; padding: 30px 38px 24px; background: linear-gradient(160deg, rgb(var(--panel-rgb) / .85), rgb(var(--panel-rgb) / .92));
  border: 1px solid var(--chip); backdrop-filter: blur(18px); box-shadow: 0 30px 80px #0006; }
.auth-card h2 { font: 700 32px/1.25 var(--font); text-align: center; }
.auth-card .sub { text-align: center; color: var(--muted); font-size: 14.5px; margin: 6px -16px 0; }   /* 12/23: 회원가입 안내가 한 줄에 들어가게 카드 안쪽 여백을 조금 씀 */
.seg { display: grid; grid-template-columns: 1fr 1fr; background: var(--bg); border-radius: 40px; padding: 5px; margin: 24px auto 4px; width: 260px; }
.seg button { border: 0; background: none; padding: 7px; border-radius: 40px; font-weight: 500; font-size: 14.5px; color: var(--soft); }
.seg button[aria-pressed='true'] { background: var(--violet); color: #fff; }
.inp { margin-top: 16px; height: 54px; border-radius: 40px; background: var(--bg); border: 1px solid var(--line); display: flex; align-items: center; gap: 12px; padding: 0 8px 0 22px; font-size: 16px; color: var(--ink); }
.inp:focus-within { border-color: var(--violet-ink); box-shadow: 0 0 0 4px #9A55FF40; }
.inp svg { flex: none; opacity: .75; }
.inp input { flex: 1; min-width: 0; height: 100%; border: 0; background: none; color: inherit; font: inherit; outline: none; }
.inp input::placeholder { color: var(--faint); }
.inp .eye { flex: none; border: 0; background: none; color: var(--muted); font-size: 13.5px; padding: 8px 14px; border-radius: 30px; }
.inp .eye:hover { color: var(--ink); background: var(--chip); }
.auth-card .go-btn { margin-top: 24px; width: 100%; height: 56px; border: 0; border-radius: 40px; background: var(--violet); color: #fff; font: 700 17px var(--font); box-shadow: 0 12px 30px #7A2BEA55; }
.auth-card .go-btn:hover { filter: brightness(1.1); }
.auth-card .go-btn:disabled { opacity: .6; }
.auth-card .alt { margin-top: 16px; text-align: center; font-size: 14.5px; color: var(--muted); }
.auth-card .alt button { border: 0; background: none; color: var(--violet-ink); font-weight: 500; margin-left: 6px; padding: 0; }
.auth-card .error { margin-top: 14px; text-align: center; }
.apk { margin-top: 24px; padding-top: 20px; border-top: 1px solid var(--line); }
.apk .h { display: flex; justify-content: space-between; font-size: 13.5px; color: var(--soft); }
.apk .h a { color: var(--violet-ink); font-weight: 500; font-size: 13px; }
.apk ul { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 12px; }
.apk li a { display: block; background: rgb(var(--bg-rgb) / .6); border: 1px solid var(--chip); border-radius: 16px; padding: 8px 6px 10px; text-align: center; }
.apk li a:hover { border-color: var(--violet2); }
.apk img, .apk .ph { width: 100%; height: 70px; object-fit: cover; object-position: 50% 20%; border-radius: 10px; aspect-ratio: auto; }
.apk b { display: block; font-size: 12.5px; font-weight: 500; letter-spacing: -.02em; margin-top: 7px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.apk small { font-size: 11.5px; color: var(--muted); }
@media (max-width: 1000px) {
  .auth-in { grid-template-columns: minmax(0, 1fr); padding-top: 100px; }
  .auth-left { padding-top: 20px; }
  .auth-bg { width: 100%; }
}
@media (max-width: 720px) { .auth-card { padding: 24px 20px 20px; } }
</style>
