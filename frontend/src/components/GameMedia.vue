<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import GameImg from './GameImg.vue'

// 상세 위쪽 미디어: 큰 화면 하나 + 아래 썸네일 줄 (트레일러 먼저, 다음 스크린샷).
// 스팀 트레일러는 HLS만 있어서 사파리는 그대로, 크롬 등은 hls.js로 튼다 (트레일러를 고를 때만 불러온다)
const props = defineProps({ media: Object, game: { type: Object, required: true } })
const items = computed(() => [
  ...(props.media?.movies || []).map((m) => ({ kind: 'movie', thumb: m.thumbnail, src: m.hls, name: m.name })),
  ...(props.media?.screenshots || []).map((s, i) => ({ kind: 'shot', thumb: s.thumbnail, src: s.full, name: `스크린샷 ${i + 1}` })),
])
const at = ref(0)
const broken = reactive(new Set()) // 스팀이 지운 썸네일은 빈 칸 대신 글자로
watch(items, () => (at.value = 0))
const cur = computed(() => items.value[at.value])

const video = ref(null)
let hls = null
async function play() {
  hls?.destroy()
  hls = null
  const v = video.value
  if (!v || cur.value?.kind !== 'movie') return
  if (v.canPlayType('application/vnd.apple.mpegurl')) {
    v.src = cur.value.src
    return
  }
  const { default: Hls } = await import('hls.js/light')
  if (!Hls.isSupported() || !video.value) return
  hls = new Hls()
  hls.loadSource(cur.value.src)
  hls.attachMedia(video.value)
}
watch([cur, video], play)
onBeforeUnmount(() => hls?.destroy())
</script>

<template>
  <div class="gm">
    <div class="gv-hero">
      <video v-if="cur?.kind === 'movie'" ref="video" :key="cur.src" :poster="cur.thumb" controls muted autoplay playsinline
        :aria-label="cur.name" />
      <img v-else-if="cur" :src="cur.src" :alt="`${game.name} ${cur.name}`" />
      <GameImg v-else :src="game.header_image" :name="game.name" :id="game.app_id" :lazy="false" />
    </div>
    <ul v-if="items.length > 1" class="gm-thumbs">
      <li v-for="(it, i) in items" :key="it.src">
        <button :aria-pressed="i === at" :aria-label="it.name" @click="at = i">
          <img v-if="!broken.has(it.thumb)" :src="it.thumb" alt="" loading="lazy" @error="broken.add(it.thumb)" />
          <span v-else class="gm-nothumb clip">{{ it.kind === 'movie' ? '트레일러' : '스크린샷' }}</span>
          <span v-if="it.kind === 'movie'" class="gm-play" aria-hidden="true">▶</span>
        </button>
      </li>
    </ul>
  </div>
</template>
