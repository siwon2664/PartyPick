<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { account } from '../account'
import { get, heroImg, maxPlayers, post, useLive, won } from '../api'
import GameImg from '../components/GameImg.vue'
import RollText from '../components/RollText.vue'
import { castVote, me, mine, pickGame } from '../votes'

// 파티 투표 (로그인 없이). 2.5초마다 새 표를 받는다. 고르는 목록은 자리가 바뀌지 않게 추천 순서 그대로 두고, 순위는 위에 따로 보여 준다
const token = useRoute().params.token
const { data, error } = useLive(() => `/api/v1/votes/${token}`, 2500)
const vote = computed(() => data.value?.data)
const name = ref(me().name)
// 12/23: 이름이 비어 있으면 로그인한 계정에 등록한 스팀 프로필의 닉네임을 넣어 둔다
watch(account, (a) => {
  if (name.value || !a?.steam_profile) return
  post('/api/recommend/profile/', { profile: a.steam_profile }).then((d) => { if (!name.value && d.nickname) name.value = d.nickname }).catch(() => {})
}, { immediate: true })
const choices = ref(mine(token).choices || {})
const owner = !!mine(token).owner
const say = ref('')
const nameBox = ref(null)
const KINDS = { like: '👍 좋아요', nope: '👎 별로' }

const count = (id, kind) => vote.value.ballots.filter((b) => b.choices[id] === kind).length
const names = (id, kind) => vote.value.ballots.filter((b) => b.choices[id] === kind).map((b) => b.name).join(', ')
// 점수 = 좋아요 − 별로. 같으면 좋아요가 많은 순, 그다음 추천 순서
const ranking = computed(() => (vote.value?.games || [])
  .map((g, i) => ({ g, i, like: count(g.app_id, 'like'), nope: count(g.app_id, 'nope') }))
  .sort((a, b) => (b.like - b.nope) - (a.like - a.nope) || b.like - a.like || a.i - b.i))
const board = computed(() => ranking.value.filter((r) => r.like).slice(0, 3))
// 추천 결과와 같은 지금 가격 (할인 반영). 못 받으면 투표에 있는 가격을 쓴다
const now = ref({})
watch(() => vote.value?.games.map((g) => g.app_id).join(','), (ids) => {
  if (ids) get(`/api/v1/games/live?ids=${ids}`).then((d) => (now.value = Object.fromEntries(d.data.map((x) => [x.app_id, x.price_krw])))).catch(() => {})
}, { immediate: true })
// 배너 그림: 정한 게임, 없으면 지금 1위, 아직 표가 없으면 추천 1위
const picked = computed(() => vote.value?.games.find((g) => g.app_id === vote.value.picked))

const banner = computed(() => picked.value || ranking.value[0]?.g)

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
  <section class="phero sub-hero vt-hero">
    <div class="phero-bg"><GameImg v-if="banner" :key="banner.app_id" :src="heroImg(banner)" :name="banner.name" :id="banner.app_id" :lazy="false" /></div>
    <div class="phero-in in">
      <p class="kick">파티 투표</p>
      <h1>{{ vote?.title || '파티 투표' }}</h1>
      <p class="lede">같이 할 게임을 골라 주세요.</p>
    </div>
  </section>

  <p v-if="!vote" class="status-box">{{ error || '투표를 불러오는 중…' }}</p>
  <div v-else class="in vt">
    <section v-if="picked" class="vt-picked" role="status">
      <span class="vt-img"><GameImg :src="picked.header_image" :name="picked.name" :id="picked.app_id" /></span>
      <div><small>투표가 끝났어요! 이 게임으로 정했어요</small><h2>{{ picked.name }}</h2>
        <p class="vt-btns"><a class="btn white sm" :href="`https://store.steampowered.com/app/${picked.app_id}`" target="_blank" rel="noopener noreferrer">스팀에서 보기</a>
          <button v-if="owner" class="ghost" @click="decide(null)">다시 투표하기</button></p></div>
    </section>

    <section class="vt-top">
      <div class="vt-box">
        <h3>지금 순위 <small><RollText :text="`${vote.ballots.length}명 참여`" /></small></h3>
        <p v-if="!board.length" class="sub">아직 좋아요가 없어요. 첫 표를 던져 주세요.</p>
        <ol v-else class="vt-board">
          <li v-for="(r, i) in board" :key="i" :style="{ '--i': i }">
            <b class="num">{{ i + 1 }}</b><RollText class="vt-name" :text="r.g.name" /><span>👍 <RollText :text="`${r.like}`" /></span>
          </li>
        </ol>
        <!-- 12/23: 게임마다 있던 "이 게임으로 정하기" 대신, 시작한 사람이 지금 1위로 투표를 끝낸다 -->
        <p v-if="owner && !picked" class="vt-end">
          <button class="btn sm" :disabled="!board.length" @click="decide(board[0].g.app_id)">투표 끝내기</button>
          <small>{{ board.length ? `지금 1위 ${board[0].g.name}(으)로 정해요` : '좋아요가 하나 이상 있어야 끝낼 수 있어요' }}</small>
        </p>
      </div>
      <div class="vt-box">
        <label class="vt-me"><h3>내 이름</h3>
          <span class="field-in"><input ref="nameBox" v-model="name" maxlength="20" placeholder="친구들에게 보일 이름" :disabled="!!picked" @change="send" /></span>
          <small v-if="say" role="status">{{ say }}</small></label>
        <p class="vt-invite"><button class="btn ghost sm" @click="copyLink">친구 초대 주소 복사</button><small v-if="invite" role="status">{{ invite }}</small></p>
        <p class="hint">{{ owner ? (account ? '가입한 친구는 스팀 프로필을 등록해 두면 화면 아래 알림으로 초대돼요.' : '로그인하고 시작하면 파티원 계정에도 투표가 떠요.') : '함께 할 친구를 더 부를 수 있어요.' }} 가입하지 않은 친구에게는 초대 주소를 보내 주세요.</p>
      </div>
    </section>

    <ul class="vt-list">
      <li v-for="g in vote.games" :key="g.app_id" :class="{ on: vote.picked === g.app_id }">
        <RouterLink class="vt-img" :to="`/games/${g.app_id}`"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></RouterLink>
        <div class="vt-info">
          <b><RouterLink :to="`/games/${g.app_id}`">{{ g.name }}</RouterLink></b>
          <small>{{ g.is_free ? '무료' : won(now[g.app_id] ?? g.price_krw) }} · {{ g.max_players ? maxPlayers(g.max_players) : '인원 확인 필요' }}<template v-if="g.positive_pct != null"> · 평가 {{ g.positive_pct }}%</template></small>
          <small v-for="(label, k) in KINDS" v-show="names(g.app_id, k)" :key="k">{{ label }}: {{ names(g.app_id, k) }}</small>
        </div>
        <div class="vt-btns" role="group" :aria-label="`${g.name} 투표`">
          <button v-for="(label, k) in KINDS" :key="k" :class="['vt-pick', k]" :aria-pressed="choices[g.app_id] === k" :disabled="!!picked" @click="choose(g.app_id, k)">
            {{ label }} <RollText class="num" :text="`${count(g.app_id, k)}`" /></button>
        </div>
      </li>
    </ul>
    <p class="hint">링크를 아는 사람은 누구나 볼 수 있어요. {{ new Date(vote.closes_at).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' }) }}에 닫혀요.</p>
  </div>
</template>

<style>
.vt { display: grid; gap: 20px; padding-top: 12px; }
.vt h3 { font: 700 21px/1.3 var(--font); }
.vt-box, .vt-list li { background: var(--panel); border: 1px solid var(--chip); border-radius: 18px; }
.vt-picked { display: flex; gap: 28px; align-items: center; padding: 24px 28px; border-radius: 18px; color: #fff; background: linear-gradient(170deg, #5A14AE, #3C0B7D); }
.vt-picked .vt-img { width: 300px; }
.vt-picked h2 { font: 700 30px/1.3 var(--font); margin: 4px 0 16px; }
.vt-picked small, .vt-picked button.ghost:not(.btn) { color: #DCCAF4; }
.vt-img { position: relative; display: block; flex: none; width: 200px; aspect-ratio: 460 / 215; border-radius: 10px; overflow: hidden; }
.vt-img img, .vt-img .ph { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; aspect-ratio: auto; }
.vt-top { display: grid; grid-template-columns: minmax(0, 1fr) 400px; gap: 20px; }
.vt-box { padding: 24px 28px; }
.vt-box h3 { margin-bottom: 14px; }
.vt-board { display: grid; gap: 12px; }
.vt-board li { display: grid; grid-template-columns: 26px minmax(0, 1fr) auto; gap: 10px; align-items: baseline; font-size: 17px; }
.vt-board li:first-child { font-size: 24px; font-weight: 700; }
.vt-board .num { color: var(--violet3); }
.vt-end { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--line); }
.vt-end small { color: var(--muted); }
.vt-me { display: grid; gap: 8px; }
.vt-me h3 { margin-bottom: 4px; }
.vt-invite { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 16px 0 8px; }
.vt-invite small { word-break: break-all; }
.vt-list { display: grid; gap: 12px; }
.vt-list li { display: flex; align-items: center; gap: 20px; padding: 14px 20px 14px 14px; }
.vt-list li.on { border-color: var(--violet2); }
.vt-info { flex: 1; min-width: 0; display: grid; gap: 3px; }
.vt-info b { font-size: 18px; font-weight: 500; }
.vt-info a:hover { color: var(--violet3); }
.vt-btns { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.vt-pick { min-height: 42px; border: 0; border-radius: 30px; padding: 8px 18px; font-size: 14.5px; font-weight: 500; background: var(--chip); white-space: nowrap; }
.vt-pick:hover:not(:disabled) { box-shadow: inset 0 0 0 1px var(--violet2); }
.vt-pick[aria-pressed='true'] { background: var(--violet); color: #fff; }
.vt-pick.nope[aria-pressed='true'] { background: var(--red); }
.vt-pick:disabled { cursor: default; opacity: .8; }
@media (max-width: 1000px) {
  .vt-top { grid-template-columns: minmax(0, 1fr); }
  .vt-list li, .vt-picked { flex-wrap: wrap; }
  .vt-list .vt-img { width: 120px; }
  .vt-list .vt-btns { width: 100%; }
  .vt-list .vt-pick { flex: 1; padding: 8px 6px; }
  .vt-picked .vt-img { width: min(300px, 100%); }
}
</style>
