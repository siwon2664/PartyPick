import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// 개발 중엔 /api 요청을 Django로 넘긴다: 같은 주소처럼 보여서 CORS 설정이 필요 없다
export default defineConfig({
  plugins: [vue()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
