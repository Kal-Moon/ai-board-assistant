import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// /api 요청을 Flask(5000)로 프록시 → 개발 중 CORS 신경 안 써도 됨
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:5000',
    },
  },
})
