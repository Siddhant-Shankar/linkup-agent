import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const api = 'http://127.0.0.1:7860'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/agent': api, '/runs': api, '/bench': api } },
})
