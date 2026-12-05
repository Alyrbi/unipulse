import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// The dev server forwards API and WebSocket traffic to FastAPI, so the
// browser talks to a single origin and no CORS or hard-coded URLs are needed.
// UNIPULSE_BACKEND comes from the environment or frontend/.env (see .env.example).
export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), ''), ...process.env }
  const backend = env.UNIPULSE_BACKEND || 'http://127.0.0.1:8000'
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': backend,
        '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
      },
    },
  }
})
