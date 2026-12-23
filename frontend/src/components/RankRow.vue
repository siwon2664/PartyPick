<script setup>
import { computed } from 'vue'
import { chatLevel } from '../api'
import GameImg from './GameImg.vue'
import RollText from './RollText.vue'

// 순위 줄 공통 모양: [순위][그림][이름+태그+줄] [1위 대비 막대] [큰 숫자 + 어제 대비]
// 바깥 (button·RouterLink, class="rank") 은 쓰는 쪽에서 정한다
const props = defineProps({
  g: { type: Object, required: true },
  bar: Number, // 0~1, 1위 대비
  big: String, // 큰 숫자 (없으면 안 씀)
  bigLabel: String,
  chat: Boolean, // 오른쪽 끝에 분당 채팅 칸을 더한다 (바깥에 class="with-chat"도 붙일 것)
  nameTo: String, // 있으면 게임 이름이 이 주소로 가는 링크 (바깥 줄을 누른 것과 따로 동작)
})
// 어제 같은 시각 대비 동접: 1.12 → ▲12%, 0.71 → ▼29%
const vs = computed(() => {
  const r = props.g.trend?.players_vs_yesterday
  if (r == null) return null
  const pct = Math.round((r - 1) * 100)
  return { cls: pct > 0 ? 'up' : pct < 0 ? 'down' : 'same', text: pct === 0 ? '어제와 같아요' : `어제보다 ${pct > 0 ? '▲' : '▼'}${Math.abs(pct)}%` }
})
</script>

<template>
  <span class="no">{{ g.rank }}</span>
  <span class="rimg"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></span>
  <span class="who">
    <span class="line"><RouterLink v-if="nameTo" class="clip name-link" :to="nameTo" @click.stop @keydown.stop><b>{{ g.name || '이름 확인 중' }}</b></RouterLink>
      <b v-else class="clip">{{ g.name || '이름 확인 중' }}</b><slot name="badge" />
      <span v-if="g.discount_pct > 0" class="sale-tag">-{{ Math.round(g.discount_pct * 100) }}%</span></span>
    <span v-if="g.tags?.length" class="rtags"><span v-for="t in g.tags.slice(0, 3)" :key="t" class="tag">{{ t }}</span></span>
    <slot />
  </span>
  <span class="rbar track"><i :style="{ width: `${Math.max(0, Math.min(1, bar ?? 0)) * 100}%` }" /></span>
  <span class="big">
    <template v-if="big"><b class="num"><RollText :text="big" /></b><small v-if="bigLabel">{{ bigLabel }}</small></template>
    <small v-if="vs" class="vs" :class="vs.cls">{{ vs.text }}</small>
  </span>
  <span v-if="chat" class="big chatcol" :title="g.chat_channels ? `Twitch 방송 ${g.chat_channels}개에서 센 값` : '채팅을 세는 방송이 없어요'">
    <template v-if="chatLevel(g.chat_per_min)">
      <span class="lv" :class="chatLevel(g.chat_per_min).cls">{{ chatLevel(g.chat_per_min).label }}</span>
      <small>분당 {{ g.chat_per_min.toLocaleString() }}개</small>
    </template>
    <b v-else class="num none">-</b>
  </span>
</template>
