<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { account } from '../account'
import { invited, openedId, parties, partyError, removeParty, wanted } from '../parties'

// 저장한 파티와 초대받은 파티 목록. 이름만 보여 준다 (이름을 안 정했으면 저장할 때 닉네임을 이어 붙인 이름이 들어간다).
// 넓은 화면에서는 홈과 추천의 오른쪽 칸, 좁은 화면에서는 추천 화면 맨 아래에 나온다
const lists = computed(() => [{ mine: true, items: parties.value }, { mine: false, items: invited.value }])

// 추천 화면이 wanted를 보고 연다. 홈에서 누르면 추천 화면으로 옮겨 간다
const route = useRoute()
const router = useRouter()
function show(p) {
  wanted.value = p
  if (route.path !== '/party') router.push('/party')
}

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
    <template v-for="l in lists" :key="l.mine">
      <template v-if="l.mine || l.items.length">
        <h3>{{ l.mine ? '내 파티' : '초대받은 파티' }} <span v-if="l.items.length" class="hint">{{ l.items.length }}개</span></h3>
        <p v-if="l.mine && partyError" class="error" role="alert">{{ partyError }}</p>
        <p v-if="!l.items.length" class="hint">추천을 받고 "파티 저장"을 누르면 여기에 모여요.</p>
        <ul v-else class="parties">
          <li v-for="p in l.items" :key="p.id" :class="{ on: openedId === p.id }">
            <button class="party" :title="p.name" @click="show(l.mine ? p : { ...p, invited: true })">
              <b class="clip">{{ p.name }}</b>
            </button>
            <button class="ghost" :aria-label="`${p.name} ${l.mine ? '삭제' : '숨기기'}`" @click="remove(p)" @blur="deleting = null">
              {{ deleting === p.id ? (l.mine ? '삭제?' : '숨기기?') : '✕' }}</button>
          </li>
        </ul>
      </template>
    </template>
    <p v-if="account === null" class="hint">이 브라우저에만 저장돼요. <RouterLink to="/login">로그인</RouterLink>하면 계정으로 옮겨요.</p>
    <p v-else-if="account && !account.steam_profile" class="hint"><RouterLink to="/account">스팀 프로필</RouterLink>을 등록하면 친구가 나를 넣어 만든 파티도 보여요.</p>
  </section>
</template>
