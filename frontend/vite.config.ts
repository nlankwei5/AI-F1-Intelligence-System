import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The Django API (HTTP + WebSockets) runs on :8000; proxy it so the app is same-origin.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
})
