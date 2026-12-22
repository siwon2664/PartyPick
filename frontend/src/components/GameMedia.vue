<script setup>
import { computed, reactive, ref, watch } from 'vue'
import GameImg from './GameImg.vue'

// 게임 상세 '트레일러와 스크린샷' (12/22 새 디자인): 큰 스크린샷 하나 + 아래 썸네일 줄.
// 트레일러는 위 배너에서 나오므로, 트레일러 썸네일(▶)을 누르면 'trailer' 이벤트로 배너 영상을 처음부터 다시 튼다
const props = defineProps({ media: Object, game: { type: Object, required: true } })
const emit = defineEmits(['trailer'])
const movies = computed(() => props.media?.movies || [])
const shots = computed(() => props.media?.screenshots || [])
const at = ref(0)
const broken = reactive(new Set()) // 스팀이 지운 썸네일은 빈 칸 대신 글자로
watch(shots, () => (at.value = 0))
const cur = computed(() => shots.value[at.value])
</script>

<template>
  <div class="gm">
    <div class="gm-big">
      <img v-if="cur" :src="cur.full" :alt="`${game.name} 스크린샷 ${at + 1}`" />
      <GameImg v-else :src="game.header_image" :name="game.name" :id="game.app_id" :lazy="false" />
      <span v-if="cur" class="gm-cap">스크린샷 {{ at + 1 }} / {{ shots.length }}</span>
      <button v-if="shots.length > 1" class="gm-nav prev" aria-label="이전 스크린샷" @click="at = (at - 1 + shots.length) % shots.length">‹</button>
      <button v-if="shots.length > 1" class="gm-nav next" aria-label="다음 스크린샷" @click="at = (at + 1) % shots.length">›</button>
    </div>
    <ul v-if="movies.length + shots.length > 1" class="gm-thumbs">
      <li v-for="(m, i) in movies" :key="m.hls">
        <button :aria-label="`트레일러 ${m.name || i + 1} 배너에서 다시 보기`" @click="emit('trailer', i)">
          <img v-if="m.thumbnail && !broken.has(m.thumbnail)" :src="m.thumbnail" alt="" loading="lazy" @error="broken.add(m.thumbnail)" />
          <span v-else class="gm-none">트레일러</span>
          <i aria-hidden="true">▶</i>
        </button>
      </li>
      <li v-for="(s, i) in shots" :key="s.full">
        <button :aria-pressed="i === at" :aria-label="`스크린샷 ${i + 1}`" @click="at = i">
          <img v-if="s.thumbnail && !broken.has(s.thumbnail)" :src="s.thumbnail" alt="" loading="lazy" @error="broken.add(s.thumbnail)" />
          <span v-else class="gm-none">스크린샷</span>
        </button>
      </li>
    </ul>
    <p v-if="movies.length" class="hint gm-tip">트레일러는 위 배너에서 나와요. 썸네일의 ▶를 누르면 배너 영상이 처음부터 다시 나와요.</p>
  </div>
</template>
