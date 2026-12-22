<script setup>
import { heroImg, posterImg } from '../api'
import GameImg from './GameImg.vue'

// 추천 결과 카드 (12/22 새 디자인): 큰 그림 위에 글자를 얹는다. feature = 1위 큰 가로 카드
// live: 지금 방송 값 ({ viewers_now }), 없으면 안 씀
const { game: g, live, feature } = defineProps({ game: { type: Object, required: true }, live: Object, feature: Boolean })
const price = g.is_free ? '무료' : g.price_krw == null ? '가격 정보 없음' : `${g.price_krw.toLocaleString()}원`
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
        <span>{{ g.max_players ? `최대 ${g.max_players}인` : '인원 정보 없음' }}</span>
        <span v-if="g.korean">한국어</span>
        <span v-if="live?.viewers_now" class="lvt">● 방송 중 {{ live.viewers_now.toLocaleString() }}명</span>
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
