<script setup>
import { num, useLive } from '../api'

const props = defineProps({ platform: { type: String, default: 'all' }, appId: Number, limit: { type: Number, default: 6 } })
const NAMES = { twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const { data, error } = useLive(() =>
  `/api/v1/live-streams?platform=${props.platform}&limit=${props.limit}${props.appId ? `&app_id=${props.appId}` : ''}`)
</script>

<template>
  <p v-if="error && !data" class="error" role="alert">{{ error }}</p>
  <p v-else-if="!data" class="sub">방송을 불러오는 중…</p>
  <p v-else-if="!data.data.length" class="sub">지금 켜진 방송이 없어요.</p>
  <ul v-else class="streams">
    <li v-for="s in data.data" :key="s.platform + s.stream_id">
      <component :is="s.url ? 'a' : 'div'" :href="s.url" target="_blank" rel="noopener noreferrer">
        <img v-if="s.thumbnail_url" :src="s.thumbnail_url" alt="" loading="lazy" />
        <b class="clip">{{ s.title || '제목 없음' }}</b>
        <span class="sub clip">{{ s.channel_name || '채널 정보 없음' }} · {{ s.name || s.category_name }}</span>
        <span class="sub">{{ NAMES[s.platform] }} · 시청자 {{ num(s.viewer_count) }}명</span>
      </component>
    </li>
  </ul>
</template>
