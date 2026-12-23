<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { account } from '../account'
import { useLive } from '../api'
import { hideVote, keepOwner, localVotes, mine } from '../votes'

// 진행 중인 투표를 모든 화면 아래에 떠 있는 알림으로 보여 준다: 내가 시작했거나, 내 스팀 프로필이 파티원인 것
const route = useRoute()
const { data, load } = useLive(() => '/api/v1/votes', 10_000)
watch(() => account.value && `${account.value.username} ${account.value.steam_profile}`, () => load())
const changed = ref(0) // 브라우저에 둔 값은 화면이 바뀔 때와 닫을 때 다시 읽는다
watch(() => route.path, () => { changed.value++; load() })
watch(data, (d) => d.data.forEach((v) => v.owner && keepOwner(v.token, v.owner)))
const list = computed(() => {
  changed.value
  const server = data.value?.data || []
  const local = localVotes().filter((v) => !server.some((s) => s.token === v.token))
  return [...server, ...local].filter((v) => !mine(v.token).hidden).slice(0, 3)
})
function hide(token) {
  hideVote(token)
  changed.value++
}
</script>

<template>
  <aside v-if="list.length && !route.path.startsWith('/vote/')" class="vote-bars" aria-label="진행 중인 투표">
    <p v-for="v in list" :key="v.token" class="vote-bar" role="status">
      <span class="clip"><b>{{ v.title }}</b> {{ v.picked ? '게임이 정해졌어요!' : v.mine ? '투표 진행 중' : '투표에 초대받았어요' }}<template v-if="v.voters"> · {{ v.voters }}명 참여</template></span>
      <RouterLink class="btn sm" :to="`/vote/${v.token}`">{{ v.picked || mine(v.token).choices ? '결과 보기' : '투표하기' }}</RouterLink>
      <button class="ghost" :aria-label="`${v.title} 투표 알림 닫기`" @click="hide(v.token)">✕</button>
    </p>
  </aside>
</template>

<style>
.vote-bars { position: fixed; z-index: 25; left: 50%; bottom: 20px; transform: translateX(-50%); width: min(620px, 100% - 32px); display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
.vote-bar { display: flex; align-items: center; gap: 12px; padding: 10px 10px 10px 22px; border-radius: 40px; background: var(--panel); border: 1px solid var(--violet2); box-shadow: 0 16px 40px #0008; }
.vote-bar > span { flex: 1; min-width: 0; }
.vote-bar b { font-weight: 500; margin-right: 6px; }
.vote-bar a, .vote-bar button { flex: none; }
</style>
