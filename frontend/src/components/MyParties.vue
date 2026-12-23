<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { account } from '../account'
import GameImg from './GameImg.vue'
import { filterChips } from '../api'
import { invited, openedId, parties, partyError, removeParty, wanted } from '../parties'

// 저장한 결과와 친구가 보여 준 결과 목록. 12/23: "저장한 결과" 화면 (/saved)에만 나오고, 카드마다 1위 게임 그림과
// 몇 명·언제·걸었던 조건·1~3위 게임을 보여 준다 (이름을 안 정했으면 저장할 때 닉네임을 이어 붙인 이름이 들어간다)
const day = (iso) => (iso ? new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' }) : '')
const games = (p) => p.result?.games || []
const crew = (p) => p.members?.length || p.result?.members?.length || 0
const chips = (p) => (p.filters ? filterChips(p.filters).slice(0, 3) : [])
const lists = computed(() => [{ mine: true, items: parties.value }, { mine: false, items: invited.value }])

// 추천 화면이 wanted를 보고 연다. 다른 화면에서 누르면 추천 화면으로 옮겨 간다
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
        <h3>{{ l.mine ? '저장한 결과' : '친구가 보여 준 결과' }} <span v-if="l.items.length" class="hint">{{ l.items.length }}개</span></h3>
        <p v-if="l.mine && partyError" class="error" role="alert">{{ partyError }}</p>
        <p v-if="!l.items.length" class="hint">추천을 받고 "결과 저장"을 누르면 여기에 모여요. <RouterLink to="/party">추천 받으러 가기</RouterLink></p>
        <ul v-else class="pcards">
          <li v-for="p in l.items" :key="p.id" class="pcard" :class="{ on: openedId === p.id }">
            <button class="pc-open" :title="`${p.name} 열기`" @click="show(l.mine ? p : { ...p, invited: true })">
              <span class="pc-img"><GameImg :src="games(p)[0]?.header_image" :name="games(p)[0]?.name" :id="games(p)[0]?.app_id" /></span>
              <span class="pc-body">
                <b class="pc-name clip">{{ p.name }}</b>
                <small class="pc-meta">
                  <span>{{ crew(p) > 1 ? `${crew(p)}명 파티` : '혼자' }}</span><span>{{ day(p.at) }}</span>
                  <span v-if="l.mine && p.shared" class="pc-shared">친구에게 보이는 중</span>
                </small>
                <span v-if="chips(p).length" class="pc-chips"><i v-for="c in chips(p)" :key="c">{{ c }}</i></span>
                <ol v-if="games(p).length" class="pc-top">
                  <li v-for="(g, k) in games(p).slice(0, 3)" :key="g.app_id"><em>{{ k + 1 }}</em><span class="clip">{{ g.name }}</span></li>
                </ol>
              </span>
            </button>
            <button class="pc-x" :aria-label="`${p.name} ${l.mine ? '삭제' : '숨기기'}`" @click="remove(p)" @blur="deleting = null">
              {{ deleting === p.id ? (l.mine ? '삭제?' : '숨기기?') : '✕' }}</button>
          </li>
        </ul>
      </template>
    </template>
    <p v-if="account === null" class="hint">이 브라우저에만 저장돼요. <RouterLink to="/login">로그인</RouterLink>하면 계정으로 옮겨요.</p>
    <p v-else-if="account && !account.steam_profile" class="hint"><RouterLink to="/account">스팀 프로필</RouterLink>을 등록하면 친구가 보여 준 결과도 여기에 떠요.</p>
  </section>
</template>

<style>
.my-parties { padding-top: 64px; display: grid; gap: 14px; }
.my-parties h3 { font: 700 22px/1.35 var(--font); }
.my-parties * + h3 { margin-top: 24px; }
.my-parties .hint a { color: var(--violet3); font-weight: 500; text-decoration: underline; text-underline-offset: 3px; }
.pcards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: 18px; }
.pcard { position: relative; min-width: 0; border-radius: 18px; overflow: hidden; background: var(--panel); border: 1px solid var(--chip); transition: transform .2s, border-color .2s; }
.pcard:hover, .pcard.on { border-color: var(--violet2); transform: translateY(-3px); }
.pc-open { display: block; width: 100%; border: 0; padding: 0; background: none; color: inherit; text-align: left; }
.pc-img { position: relative; display: block; aspect-ratio: 460 / 215; overflow: hidden; }
.pc-img img, .pc-img .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; aspect-ratio: auto; }
.pc-body { display: grid; gap: 10px; padding: 16px 20px 20px; }
.pc-name { font: 700 19px/1.3 var(--font); }
.pc-meta { display: flex; flex-wrap: wrap; gap: 4px 12px; color: var(--soft); font-size: 13.5px; }
.pc-shared { color: var(--violet-ink); font-weight: 500; }
.pc-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.pc-chips i { font-style: normal; font-size: 12.5px; background: var(--chip); border-radius: 20px; padding: 2px 11px; color: var(--soft); }
.pc-top { display: grid; gap: 6px; padding-top: 12px; border-top: 1px solid var(--line); }
.pc-top li { display: grid; grid-template-columns: 22px minmax(0, 1fr); align-items: baseline; font-size: 14.5px; }
.pc-top li:first-child { font-weight: 700; font-size: 15.5px; }
.pc-top em { font-style: normal; font-weight: 700; color: var(--violet3); }
.pc-x { position: absolute; top: 10px; right: 10px; min-width: 34px; height: 34px; padding: 0 10px; border: 0; border-radius: 20px; background: rgba(0, 0, 0, .55); color: #fff; font-size: 13px; backdrop-filter: blur(4px); }
.pc-x:hover { background: rgba(0, 0, 0, .75); }
</style>
