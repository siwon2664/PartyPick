<script setup>
import { computed } from 'vue'
import { heroImg, maxPlayers, posterImg } from '../api'
import GameImg from './GameImg.vue'

// 추천 결과 카드 (12/22 새 디자인): 큰 그림 위에 글자를 얹는다. feature = 1위 큰 가로 카드
// 12/23: 정보 줄이 넘쳐서 "한국어"를 빼고 (거의 다 한국어라) 총비용은 "총 M원"으로 줄였다
// live: 지금 방송 값 ({ viewers_now }), 없으면 안 씀. crew: 함께 할 사람 수
const { game: g, live, feature, crew } = defineProps({ game: { type: Object, required: true }, live: Object, feature: Boolean, crew: Number })
// 저장한 추천을 열면 카드를 그린 뒤에 새 가격이 온다
const price = computed(() => (g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`))
// 모두 새로 살 때 드는 돈 (추천은 파티원 누구도 없는 게임만 나온다)
const total = computed(() => (crew > 1 && !g.is_free && g.price_krw ? `총 ${(g.price_krw * crew).toLocaleString()}원` : ''))
</script>

<template>
  <li v-tilt="!feature" class="rcard" :class="{ feat: feature }">
    <RouterLink class="rc-img" :to="`/games/${g.app_id}`" tabindex="-1" aria-hidden="true">
      <GameImg :src="feature ? heroImg(g) : posterImg(g)" :name="g.name" :id="g.app_id" :lazy="!feature" />
    </RouterLink>
    <div class="tp"><em><slot name="badge" /></em><u v-if="g.discount_pct > 0" class="off">-{{ Math.round(g.discount_pct * 100) }}%</u></div>
    <div class="ov">
      <p v-if="feature" class="lab">가장 잘 맞는 게임</p>
      <h3 class="nm"><RouterLink :to="`/games/${g.app_id}`">{{ g.name }}</RouterLink></h3>
      <p class="key">
        <b>{{ price }}</b>
        <span v-if="total">{{ total }}</span>
        <span>{{ g.max_players ? maxPlayers(g.max_players, '인') : '인원 확인 필요' }}</span>
        <!-- 평가·방송·스팀 링크는 한 덩어리로 줄을 바꾼다 (스팀 링크만 혼자 떨어지지 않게) -->
        <span class="tail">
          <span v-if="g.positive_pct != null">평가 {{ g.positive_pct }}%</span>
          <span v-if="live?.viewers_now" class="lvt">● 방송 중 {{ live.viewers_now.toLocaleString() }}명</span>
          <a :href="`https://store.steampowered.com/app/${g.app_id}`" target="_blank" rel="noopener noreferrer" :aria-label="`${g.name} 스팀 상점`">스팀 ↗</a>
        </span>
      </p>
      <p v-if="g.tags?.length" class="tg"><i v-for="t in g.tags.slice(0, feature ? 5 : 3)" :key="t">{{ t }}</i></p>
      <p v-if="g.reason" class="why">{{ g.reason }}</p>
      <div class="rc-act">
        <slot name="action" />
        <RouterLink v-if="feature" class="btn ghost" :to="`/games/${g.app_id}`">게임 자세히 보기</RouterLink>
      </div>
    </div>
  </li>
</template>
