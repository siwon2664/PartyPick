<script setup>
import { ref, watch } from 'vue'
import { clock, num, useLive } from '../api'
import GameImg from '../components/GameImg.vue'
import PageHead from '../components/PageHead.vue'
import StreamList from '../components/StreamList.vue'

// 방송 탭: 플랫폼 하나를 고르면 위 (시청자 많은 게임)와 아래 (지금 방송 채널)가 같이 바뀐다.
// 위에서 게임을 누르면 아래 채널이 그 게임으로 걸러진다 (다시 누르면 해제)
const PLATFORMS = { all: '전체', twitch: 'Twitch', chzzk: '치지직', soop: 'SOOP' }
const platform = ref('all')
const picked = ref(null)
watch(platform, () => (picked.value = null))

const { data, error, load } = useLive(() => `/api/v1/trends?window=1h&sort=viewers&platform=${platform.value}&limit=10`)
const viewers = (g) => g.trend.viewers_now
const pick = (g) => (picked.value = picked.value?.app_id === g.app_id ? null : g)
</script>

<template>
  <PageHead label="방송" tone="coin" title="지금 방송에서 많이 보는 게임.">Twitch · 치지직 · SOOP 지금 시청자 기준이에요. 1분마다 새로 고쳐요.</PageHead>

  <div class="toolbar">
    <div class="tabs" role="group" aria-label="방송 플랫폼">
      <button v-for="(name, k) in PLATFORMS" :key="k" :aria-pressed="platform === k" @click="platform = k">{{ name }}</button>
    </div>
  </div>

  <section>
    <h3><i class="ld" />시청자 많은 게임</h3>
    <p v-if="data" class="recent">{{ clock(data.meta.updated_at) }} 갱신 · 게임을 누르면 아래 방송이 그 게임만 보여요.</p>
    <p v-if="error" class="error" role="alert">{{ error }} <button @click="load">다시 시도</button></p>
    <p v-if="!data && !error" class="sub">불러오는 중…</p>
    <p v-if="data && !data.data.length" class="sub">지금 방송 중인 게임이 없어요.</p>
    <ol v-if="data" class="ranks">
      <li v-for="g in data.data" :key="g.app_id">
        <button class="rank wide" :aria-pressed="picked?.app_id === g.app_id" @click="pick(g)">
          <span class="no">{{ g.rank }}</span>
          <span class="rimg"><GameImg :src="g.header_image" :name="g.name" :id="g.app_id" /></span>
          <span class="who">
            <b class="clip">{{ g.name || '이름 확인 중' }}</b>
            <span v-if="platform === 'all'" class="plats">
              <span v-for="p in g.platforms" :key="p.platform" class="chip">{{ PLATFORMS[p.platform] }} <b>{{ num(p.viewers_now) }}</b></span>
            </span>
          </span>
          <span class="big"><b class="num">{{ num(viewers(g)) }}</b><small>시청자</small></span>
          <span />
        </button>
      </li>
    </ol>
  </section>

  <section>
    <h3>지금 방송 <small v-if="picked" class="sub">· {{ picked.name }} <button class="ghost" @click="picked = null">해제</button></small></h3>
    <StreamList :platform="platform" :app-id="picked?.app_id" :limit="30" />
  </section>
</template>
