import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'VITE_')
  const apiTarget = env.VITE_DEV_API_TARGET || 'http://127.0.0.1:8000'
  return {
    plugins: [react(), tailwindcss()],
    server: {
      proxy: {
        '/health': { target: apiTarget, changeOrigin: false },
        '/recompute': { target: apiTarget, changeOrigin: false },
        '/fix': { target: apiTarget, changeOrigin: false },
      },
    },
  }
})
