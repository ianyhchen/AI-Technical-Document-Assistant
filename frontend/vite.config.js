import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const proxy = {
  '/api/': {
    target: process.env.FASTAPI_URL || 'http://127.0.0.1:8000',
    rewrite: (path) => path.slice('/api'.length),
  },
}

export default defineConfig({
  plugins: [vue()],
  server: { proxy },
  preview: { proxy },
})
