import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Chạy thử giao diện: npm run dev (máy chủ app Ảnh bìa chạy ở cổng 8010)
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: { '/api': 'http://127.0.0.1:8010', '/media': 'http://127.0.0.1:8010' },
  },
})
