<script setup>
import PageHead from '../components/PageHead.vue'
</script>

<template>
  <PageHead label="404" title="없는 주소예요.">주소가 바뀌었거나 잘못 들어왔어요.</PageHead>
  <p><RouterLink class="search" to="/">홈으로 가기</RouterLink></p>
</template>
