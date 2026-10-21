import react from '@vitejs/plugin-react'
import { configDefaults, defineConfig } from 'vitest/config'

// The dev server forwards /api to the FastAPI backend, so the client can use
// same-origin relative URLs. 127.0.0.1 rather than localhost: on Windows,
// Node may resolve localhost to ::1 while uvicorn listens on IPv4 only.
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    globals: true,
    // e2e/ holds the Playwright suite (npm run test:e2e), not Vitest tests.
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
})
