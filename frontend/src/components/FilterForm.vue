<script setup>
import { ref } from 'vue'
import { post } from '../api'

const filters = defineModel({ required: true })
const query = ref('')
const loading = ref(false)
const error = ref('')

// 자연어 → 조건 칸 채우기. 사용자가 확인하고 고친 뒤 추천을 누르는 흐름
async function parse() {
  loading.value = true
  error.value = ''
  try {
    const { filters: f } = await post('/api/recommend/parse/', { query: query.value })
    Object.assign(filters.value, {
      players: f.players ?? null,
      korean: !!f.korean,
      max_price: f.max_price ?? null,
      free_only: !!f.free_only,
      tags: (f.tags || []).join(', '),
      exclude_tags: (f.exclude_tags || []).join(', '),
    })
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section>
    <h3>조건</h3>
    <form class="row" @submit.prevent="parse">
      <input v-model="query" maxlength="300" placeholder="예: 넷이서 할 만원 이하 협동 게임, 공포는 빼고" />
      <button :disabled="!query.trim() || loading">{{ loading ? '해석 중…' : '조건으로 바꾸기' }}</button>
    </form>
    <p class="hint"><span class="tag-llm">AI</span> 말로 쓰면 아래 칸을 채워 드려요. 확인하고 고친 뒤 추천을 눌러 주세요.</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div class="field-grid">
      <label>인원 <input v-model.number="filters.players" type="number" min="1" max="100" placeholder="제한 없음" /></label>
      <label>최대 가격(원) <input v-model.number="filters.max_price" type="number" min="0" step="1000" placeholder="제한 없음" /></label>
      <label>꼭 있어야 할 태그 <input v-model="filters.tags" placeholder="협동, 생존" /></label>
      <label>빼고 싶은 태그 <input v-model="filters.exclude_tags" placeholder="공포" /></label>
      <label class="check"><input v-model="filters.korean" type="checkbox" /> 한국어 지원</label>
      <label class="check"><input v-model="filters.free_only" type="checkbox" /> 무료 게임만</label>
    </div>
  </section>
</template>
