<script setup>
import { ref } from 'vue'
import { account } from '../account'
import { openedId, parties, partyError, removeParty, wanted } from '../parties'

// 저장한 파티 목록. 넓은 화면에서는 오른쪽 칸, 좁은 화면에서는 추천 화면 맨 아래에 나온다
const who = (m, i) => m.nickname || (i === 0 ? '나' : `친구 ${i}`)
const day = (iso) => new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' })

const deleting = ref(null) // ✕를 한 번 누른 파티. 한 번 더 눌러야 지운다
async function remove(p) {
  if (deleting.value !== p.id) return (deleting.value = p.id)
  try {
    await removeParty(p)
  } catch (e) { partyError.value = e.message }
  deleting.value = null
}
</script>

<template>
  <section class="my-parties">
    <h3>내 파티 <span v-if="parties.length" class="hint">{{ parties.length }}개</span></h3>
    <p v-if="partyError" class="error" role="alert">{{ partyError }}</p>
    <p v-if="!parties.length" class="hint">추천을 받고 "파티 저장"을 누르면 여기에 모여요.</p>
    <ul v-else class="parties">
      <li v-for="p in parties" :key="p.id" :class="{ on: openedId === p.id }">
        <button class="party" :title="p.name" @click="wanted = p">
          <b class="clip">{{ p.name }}</b>
          <small class="clip">{{ p.members.map(who).join(', ') }}</small>
          <small class="clip">{{ day(p.at) }} · {{ p.result.games[0]?.name }} 등 {{ p.result.games.length }}개</small>
        </button>
        <button class="ghost" :aria-label="`${p.name} 삭제`" @click="remove(p)" @blur="deleting = null">{{ deleting === p.id ? '삭제?' : '✕' }}</button>
      </li>
    </ul>
    <p v-if="account === null" class="hint">이 브라우저에만 저장돼요. <RouterLink to="/login">로그인</RouterLink>하면 계정으로 옮겨요.</p>
  </section>
</template>
