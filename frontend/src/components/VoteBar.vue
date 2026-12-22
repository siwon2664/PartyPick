<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { account } from '../account'
import { useLive } from '../api'
import { hideVote, keepOwner, localVotes, mine } from '../votes'

// 진행 중인 투표를 모든 화면 위쪽에 보여 준다: 내가 시작했거나, 내 스팀 프로필이 파티원인 것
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
  <aside v-if="list.length && !route.path.startsWith('/vote/')" class="wrap vote-bars" aria-label="진행 중인 투표">
    <p v-for="v in list" :key="v.token" class="vote-bar" role="status">
      <span class="clip"><b>{{ v.title }}</b> {{ v.picked ? '게임이 정해졌어요!' : v.mine ? '투표 진행 중' : '투표에 초대받았어요' }}<template v-if="v.voters"> · {{ v.voters }}명 참여</template></span>
      <RouterLink class="search sm" :to="`/vote/${v.token}`">{{ v.picked || mine(v.token).choices ? '결과 보기' : '투표하기' }}</RouterLink>
      <button class="ghost" :aria-label="`${v.title} 투표 알림 닫기`" @click="hide(v.token)">✕</button>
    </p>
  </aside>
</template>
