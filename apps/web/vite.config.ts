import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: { '/v1': 'http://localhost:8000', '/healthz': 'http://localhost:8000', '/.well-known/attestra-keys.json': 'http://localhost:8000' },
  },
})
