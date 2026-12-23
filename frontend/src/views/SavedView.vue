<script setup>
import MyParties from '../components/MyParties.vue'

// 12/23: 저장한 결과와 친구가 보여 준 결과 목록만 따로 보는 화면. 오른쪽 위 내 아이디 메뉴에서 들어온다
</script>

<template>
  <section class="phero sub-hero">
    <div class="phero-in in">
      <p class="kick">저장한 결과</p>
      <h1>저장해 둔 추천을 다시 봐요.</h1>
      <p class="lede">누르면 추천 화면에서 그 결과를 그대로 열어요.</p>
    </div>
  </section>
  <MyParties class="in saved-page" />
</template>

<style>
.saved-page { padding-top: 12px; padding-bottom: 40px; }
</style>
