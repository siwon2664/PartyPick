<script setup>
import { ref } from 'vue'
import { emptyFilters, recommend, STATUS } from '../api'
import FilterForm from '../components/FilterForm.vue'
import GameCard from '../components/GameCard.vue'
import PageHead from '../components/PageHead.vue'
import PartyHud from '../components/PartyHud.vue'

const me = ref('')
const filters = ref(emptyFilters())
const result = ref(null)
const loading = ref(false)
const error = ref('')

// 후보가 2.4만 개라 상위권은 %가 0.0x로 뭉개진다: 100위 안은 등수, 밖은 %
const rankLabel = (g) => (g.rank <= 100 ? `내 취향 ${g.rank}위` : `내 취향 상위 ${g.top_pct < 1 ? g.top_pct.toFixed(1) : Math.round(g.top_pct)}%`)

async function submit() {
  if (!me.value.trim()) return (error.value = '스팀 ID나 프로필 주소를 넣어 주세요')
  loading.value = true
  error.value = ''
  try {
    result.value = await recommend([me.value.trim()], filters.value)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <PageHead label="솔로" tone="sky" title="나한테 맞는 게임을 찾아요.">내 스팀 플레이 기록으로 취향을 보고, 아직 없는 게임과 사 두고 덜 해 본 게임을 골라 드려요.</PageHead>

  <div class="forge">
  <div class="forge-main">
  <section>
    <h3>내 스팀 계정</h3>
    <form class="row" @submit.prevent="submit">
      <input v-model="me" placeholder="스팀 ID 또는 프로필 주소" />
    </form>
  </section>

  <FilterForm v-model="filters" />
  </div>

  <PartyHud title="내 상태" :filters="filters">
    <button class="primary" :disabled="loading" @click="submit">
      {{ loading ? '추천 중… (처음엔 20초쯤 걸려요)' : '▶ 내 추천 받기' }}
    </button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </PartyHud>
  </div>

  <template v-if="result">
    <p v-if="STATUS[result.members[0].status]" class="notes">{{ STATUS[result.members[0].status] }}</p>

    <section>
      <h3>새로 해 볼 만한 게임</h3>
      <p v-if="!result.games.length" class="sub">조건에 맞는 게임이 없어요. 조건을 조금 풀어 보세요.</p>
      <ol class="cards">
        <GameCard v-for="g in result.games" :key="g.app_id" :game="g">
          <template #badge>{{ rankLabel(g) }}</template>
        </GameCard>
      </ol>
    </section>

    <section v-if="result.backlog.length">
      <h3>사 두고 덜 해 본 게임</h3>
      <p class="sub">다른 보유자보다 적게 플레이한 게임 중 취향에 가까운 순서예요.</p>
      <ol class="cards">
        <GameCard v-for="g in result.backlog" :key="g.app_id" :game="g" />
      </ol>
    </section>
  </template>
</template>
