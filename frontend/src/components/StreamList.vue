<script setup>
import { reactive } from 'vue'
import { num, useLive } from '../api'
import RollText from './RollText.vue'

// 지금 방송 채널 카드 격자 (서버가 시청자 많은 순으로 주고, 성인 방송은 뺀다)
const props = defineProps({ platform: { type: String, default: 'all' }, appId: Number, limit: { type: Number, default: 6 } })
const NAMES = { twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const { data, error } = useLive(() =>
  `/api/v1/live-streams?platform=${props.platform}&limit=${props.limit}${props.appId ? `&app_id=${props.appId}` : ''}`)
const broken = reactive(new Set())   // 깨진 썸네일
const key = (s) => s.platform + s.stream_id
// 12/22 시험: 방송을 켠 지 얼마나 됐는지 (시작 시각이 없으면 안 씀)
const since = (iso) => {
  if (!iso) return null
  const m = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 60000))
  return m < 60 ? `${m}분째` : `${Math.floor(m / 60)}시간째`
}
</script>

<template>
  <p v-if="error && !data" class="error" role="alert">{{ error }}</p>
  <p v-else-if="!data" class="sub">방송을 불러오는 중…</p>
  <p v-else-if="!data.data.length" class="sub">지금 켜진 방송이 없어요.</p>
  <ul v-else class="streams">
    <li v-for="(s, i) in data.data" :key="key(s)" :style="{ '--i': i, '--step': '.05s' }">
      <!-- 방송 주소가 없으면 누를 수 없는 칸 -->
      <component :is="s.url ? 'a' : 'div'" :href="s.url || undefined" :target="s.url ? '_blank' : undefined"
        :rel="s.url ? 'noopener noreferrer' : undefined" :class="{ off: !s.url }">
        <span class="st-thumb">
          <img v-if="s.thumbnail_url && !broken.has(key(s))" :src="s.thumbnail_url" alt="" loading="lazy" @error="broken.add(key(s))" />
          <span v-else class="st-none">{{ NAMES[s.platform] || s.platform }}</span>
          <i class="st-plat" :class="s.platform">{{ NAMES[s.platform] || s.platform }}</i>
          <i class="st-view"><span class="down">●</span> <RollText :text="num(s.viewer_count)" /></i>
          <i v-if="since(s.started_at)" class="st-since">{{ since(s.started_at) }}</i>
        </span>
        <b class="clip">{{ s.title || '제목 없음' }}</b>
        <span class="sub clip">{{ s.channel_name || '채널 정보 없음' }}<template v-if="!appId"> · {{ s.name || s.category_name || '-' }}</template></span>
      </component>
    </li>
  </ul>
</template>
