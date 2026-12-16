<script setup>
import { reactive, ref } from 'vue'

const MAX_MEMBERS = 8
const STATUS = {
  private: '프로필 비공개: 이 사람 취향은 반영하지 못했어요',
  playtime_hidden: '플레이 시간 비공개: 보유 목록만 반영했어요',
}

const members = ref(['', ''])
const query = ref('')
const filters = reactive({ players: null, korean: false, max_price: null, free_only: false, tags: '', exclude_tags: '' })
const result = ref(null)
const loading = ref('')            // '' | 'parse' | 'party'
const error = ref('')

const splitTags = (s) => s.split(',').map((t) => t.trim()).filter(Boolean)

async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `서버 오류 (${res.status})`)
  return data
}

async function run(kind, fn) {
  loading.value = kind
  error.value = ''
  try {
    await fn()
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = ''
  }
}

// 자연어 → 조건 칸 채우기. 사용자가 확인하고 고친 뒤 추천을 누르는 흐름
const parse = () => run('parse', async () => {
  const { filters: f } = await post('/api/recommend/parse/', { query: query.value })
  Object.assign(filters, {
    players: f.players ?? null,
    korean: !!f.korean,
    max_price: f.max_price ?? null,
    free_only: !!f.free_only,
    tags: (f.tags || []).join(', '),
    exclude_tags: (f.exclude_tags || []).join(', '),
  })
})

const recommend = () => run('party', async () => {
  const ids = members.value.map((m) => m.trim()).filter(Boolean)
  if (!ids.length) throw new Error('스팀 ID나 프로필 주소를 한 명 이상 넣어 주세요')
  result.value = await post('/api/recommend/party/', {
    members: ids,
    filters: {
      players: filters.players || null,
      korean: filters.korean,
      max_price: filters.max_price === '' ? null : filters.max_price,
      free_only: filters.free_only,
      tags: splitTags(filters.tags),
      exclude_tags: splitTags(filters.exclude_tags),
    },
  })
})

const price = (g) => g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`
</script>

<template>
  <main>
    <h1>파티픽</h1>
    <p class="sub">같이 할 사람들의 스팀 계정을 넣으면, 모두의 취향에 맞는 게임을 골라 드려요.</p>

    <section>
      <h2>파티원</h2>
      <div v-for="(_, i) in members" :key="i" class="row">
        <input v-model="members[i]" :placeholder="`파티원 ${i + 1}: 스팀 ID 또는 프로필 주소`" />
        <button v-if="members.length > 1" class="ghost" @click="members.splice(i, 1)" aria-label="파티원 삭제">✕</button>
      </div>
      <button v-if="members.length < MAX_MEMBERS" class="ghost" @click="members.push('')">+ 파티원 추가</button>
    </section>

    <section>
      <h2>조건</h2>
      <form class="row" @submit.prevent="parse">
        <input v-model="query" maxlength="300" placeholder="예: 넷이서 할 만원 이하 협동 게임, 공포는 빼고" />
        <button :disabled="!query.trim() || !!loading">{{ loading === 'parse' ? '해석 중…' : '조건으로 바꾸기' }}</button>
      </form>
      <div class="grid">
        <label>인원 <input v-model.number="filters.players" type="number" min="1" max="100" placeholder="파티원 수" /></label>
        <label>최대 가격(원) <input v-model.number="filters.max_price" type="number" min="0" step="1000" placeholder="제한 없음" /></label>
        <label>꼭 있어야 할 태그 <input v-model="filters.tags" placeholder="협동, 생존" /></label>
        <label>빼고 싶은 태그 <input v-model="filters.exclude_tags" placeholder="공포" /></label>
        <label class="check"><input v-model="filters.korean" type="checkbox" /> 한국어 지원</label>
        <label class="check"><input v-model="filters.free_only" type="checkbox" /> 무료 게임만</label>
      </div>
    </section>

    <button class="primary" :disabled="!!loading" @click="recommend">
      {{ loading === 'party' ? '추천 중… (처음엔 20초쯤 걸려요)' : '게임 추천 받기' }}
    </button>
    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <section v-if="result">
      <ul class="notes">
        <template v-for="(m, i) in result.members" :key="i">
          <li v-if="STATUS[m.status]">파티원 {{ i + 1 }} · {{ STATUS[m.status] }}</li>
        </template>
      </ul>
      <p v-if="!result.games.length">조건에 맞는 게임이 없어요. 조건을 조금 풀어 보세요.</p>
      <ol class="games">
        <li v-for="g in result.games" :key="g.app_id">
          <a :href="`https://store.steampowered.com/app/${g.app_id}`" target="_blank" rel="noopener">
            <img :src="g.header_image" :alt="g.name" loading="lazy" />
          </a>
          <div>
            <h3>{{ g.name }}</h3>
            <p class="meta">
              {{ price(g) }} · {{ g.max_players ? `최대 ${g.max_players}인` : '인원 정보 없음' }}{{ g.korean ? ' · 한국어' : '' }}
            </p>
            <p class="tags"><span v-for="t in g.tags" :key="t">{{ t }}</span></p>
            <p v-if="g.reason" class="reason">{{ g.reason }}</p>
          </div>
        </li>
      </ol>
    </section>
  </main>
</template>
