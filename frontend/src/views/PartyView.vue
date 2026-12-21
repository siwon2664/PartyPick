<script setup>
import { ref } from 'vue'
import { emptyFilters, recommend, STATUS } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import PageHead from '../components/PageHead.vue'
import PartyHud from '../components/PartyHud.vue'

const MAX_MEMBERS = 8
const members = ref(['', ''])
const filters = ref(emptyFilters())
const result = ref(null)
const loading = ref(false)
const error = ref('')

async function submit() {
  const ids = members.value.map((m) => m.trim()).filter(Boolean)
  if (!ids.length) return (error.value = '스팀 ID나 프로필 주소를 한 명 이상 넣어 주세요')
  loading.value = true
  error.value = ''
  try {
    result.value = await recommend(ids, filters.value)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <PageHead label="파티 추천" title="같이 할 게임을 골라요.">같이 할 사람들의 스팀 계정을 넣으면, 모두의 취향에 맞는 게임을 골라 드려요.</PageHead>

  <div class="forge">
  <div class="forge-main">
  <section>
    <h3>파티원</h3>
    <div v-for="(_, i) in members" :key="i" class="row">
      <input v-model="members[i]" :placeholder="`파티원 ${i + 1}: 스팀 ID 또는 프로필 주소`" />
      <button v-if="members.length > 1" class="ghost" @click="members.splice(i, 1)" aria-label="파티원 삭제">✕</button>
    </div>
    <button v-if="members.length < MAX_MEMBERS" class="ghost" @click="members.push('')">+ 파티원 추가</button>
  </section>

  <FilterForm v-model="filters" />
  </div>

  <PartyHud title="파티 상태" :filters="filters" :count="members.filter((m) => m.trim()).length" :max="MAX_MEMBERS">
    <button class="primary" :disabled="loading" @click="submit">
      {{ loading ? '추천 중… (처음엔 20초쯤 걸려요)' : '▶ 게임 추천 받기' }}
    </button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </PartyHud>
  </div>

  <section v-if="result">
    <h3>추천 결과</h3>
    <ul class="notes">
      <template v-for="(m, i) in result.members" :key="i">
        <li v-if="STATUS[m.status]">파티원 {{ i + 1 }} · {{ STATUS[m.status] }}</li>
      </template>
    </ul>
    <p v-if="!result.games.length" class="sub">조건에 맞는 게임이 없어요. 조건을 조금 풀어 보세요.</p>
    <ol class="cards">
      <GameCard v-for="(g, i) in result.games" :key="g.app_id" :game="g">
        <template #badge>#{{ i + 1 }}</template>
      </GameCard>
    </ol>
  </section>
</template>
