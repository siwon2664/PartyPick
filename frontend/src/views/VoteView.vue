<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { account } from '../account'
import { maxPlayers, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import PageHead from '../components/PageHead.vue'
import RollText from '../components/RollText.vue'
import { castVote, me, mine, pickGame } from '../votes'

// 파티 투표 (로그인 없이). 2.5초마다 새 표를 받는다. 고르는 목록은 자리가 바뀌지 않게 추천 순서 그대로 두고, 순위는 위에 따로 보여 준다
const token = useRoute().params.token
const { data, error } = useLive(() => `/api/v1/votes/${token}`, 2500)
const vote = computed(() => data.value?.data)
const name = ref(me().name)
const choices = ref(mine(token).choices || {})
const owner = !!mine(token).owner
const say = ref('')
const nameBox = ref(null)
const KINDS = { like: '👍 좋아요', nope: '👎 별로', played: '✔ 이미 해봄' }

const count = (id, kind) => vote.value.ballots.filter((b) => b.choices[id] === kind).length
const names = (id, kind) => vote.value.ballots.filter((b) => b.choices[id] === kind).map((b) => b.name).join(', ')
// 점수 = 좋아요 − 별로. 같으면 좋아요가 많은 순, 그다음 추천 순서
const ranking = computed(() => (vote.value?.games || [])
  .map((g, i) => ({ g, i, like: count(g.app_id, 'like'), nope: count(g.app_id, 'nope') }))
  .sort((a, b) => (b.like - b.nope) - (a.like - a.nope) || b.like - a.like || a.i - b.i))
const board = computed(() => ranking.value.filter((r) => r.like).slice(0, 3))
const picked = computed(() => vote.value?.games.find((g) => g.app_id === vote.value.picked))

// 빠르게 여러 번 누르면 앞 요청이 끝난 뒤 마지막 상태를 보낸다
let queue = Promise.resolve()
function choose(id, kind) {
  if (!name.value.trim()) {
    say.value = '이름을 먼저 넣어 주세요'
    return nameBox.value?.focus()
  }
  const { [id]: was, ...others } = choices.value
  choices.value = was === kind ? others : { ...others, [id]: kind }
  send()
}
function send() {
  if (!name.value.trim() || !Object.keys(choices.value).length && !mine(token).choices) return
  queue = queue.then(async () => {
    try {
      data.value = { data: await castVote(token, name.value.trim(), choices.value) }
      say.value = '✓ 투표했어요. 언제든 바꿀 수 있어요.'
    } catch (e) {
      say.value = e.message
    }
  })
}
// 가입하지 않은 친구는 이 주소로 들어온다
const link = location.origin + location.pathname
const invite = ref('')
async function copyLink() {
  invite.value = await navigator.clipboard.writeText(link).then(() => '✓ 주소를 복사했어요', () => link)
}
async function decide(id) {
  try {
    data.value = { data: await pickGame(token, id, vote.value.picked) }
    if (id) scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e) { say.value = e.message }
}
</script>

<template>
  <PageHead label="파티 투표" :title="vote?.title || '파티 투표'">같이 할 게임을 골라 주세요. 로그인 없이 투표할 수 있어요.</PageHead>
  <p v-if="!vote" class="sub">{{ error || '투표를 불러오는 중…' }}</p>
  <template v-else>
    <section v-if="picked" class="vt-picked" role="status">
      <span class="vt-img"><GameImg :src="picked.header_image" :name="picked.name" :id="picked.app_id" /></span>
      <div><small>이 게임으로 정했어요!</small><h3>{{ picked.name }}</h3>
        <p class="vt-btns"><a class="search sm" :href="`https://store.steampowered.com/app/${picked.app_id}`" target="_blank" rel="noopener noreferrer">스팀에서 보기</a>
          <button v-if="owner" class="ghost" @click="decide(null)">다시 투표하기</button></p></div>
    </section>

    <div class="vt-invite">
      <span class="hint">{{ owner ? (account ? '스팀 프로필을 등록한 파티원에게는 사이트 위쪽에 이 투표가 떠요.' : '로그인하고 시작하면 파티원 계정에도 투표가 떠요.') : '함께 할 친구를 더 부를 수 있어요.' }} 가입하지 않은 친구는 주소로 부르세요.</span>
      <button class="ghost" @click="copyLink">친구 초대 주소 복사</button><small v-if="invite" role="status">{{ invite }}</small>
    </div>

    <section class="vt-top">
      <div>
        <h3>지금 순위 <small class="sub"><RollText :text="`${vote.ballots.length}명 참여`" /></small></h3>
        <p v-if="!board.length" class="sub">아직 좋아요가 없어요. 첫 표를 던져 주세요.</p>
        <ol v-else class="vt-board">
          <li v-for="(r, i) in board" :key="i" :style="{ '--i': i }">
            <b class="num">{{ i + 1 }}</b><RollText class="vt-name" :text="r.g.name" /><span>👍 <RollText :text="`${r.like}`" /></span>
          </li>
        </ol>
      </div>
      <label class="vt-me">내 이름
        <input ref="nameBox" v-model="name" maxlength="20" placeholder="친구들에게 보일 이름" :disabled="!!picked" @change="send" />
        <small role="status">{{ say || '고르면 바로 저장돼요.' }}</small>
      </label>
    </section>

    <ul class="vt-list">
      <li v-for="g in vote.games" :key="g.app_id" :class="{ on: vote.picked === g.app_id }">
        <RouterLink class="vt-img" :to="`/games/${g.app_id}`"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></RouterLink>
        <div class="vt-info">
          <b><RouterLink :to="`/games/${g.app_id}`">{{ g.name }}</RouterLink></b>
          <small>{{ g.is_free ? '무료' : won(g.price_krw) }} · {{ g.max_players ? maxPlayers(g.max_players) : '인원 확인 필요' }}<template v-if="g.positive_pct != null"> · 평가 {{ g.positive_pct }}%</template></small>
          <small v-for="(label, k) in KINDS" v-show="names(g.app_id, k)" :key="k">{{ label }}: {{ names(g.app_id, k) }}</small>
        </div>
        <div class="vt-btns" role="group" :aria-label="`${g.name} 투표`">
          <button v-for="(label, k) in KINDS" :key="k" :class="['vt-pick', k]" :aria-pressed="choices[g.app_id] === k" :disabled="!!picked" @click="choose(g.app_id, k)">
            {{ label }} <RollText class="num" :text="`${count(g.app_id, k)}`" /></button>
          <button v-if="owner && !picked" class="search sm" @click="decide(g.app_id)">이 게임으로 정하기</button>
        </div>
      </li>
    </ul>
    <p class="hint">링크를 아는 사람은 누구나 볼 수 있어요. {{ new Date(vote.closes_at).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' }) }}에 닫혀요.</p>
  </template>
</template>
