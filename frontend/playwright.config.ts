import { defineConfig, devices } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { E2E_BACKEND_PORT, E2E_FRONTEND_PORT, E2E_REP_TOKEN } from './e2e/env'

const frontendDir = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(frontendDir, '..')
// Relative to repoRoot, so the Hebrew part of the path never goes through the shell.
const venvPython =
  process.platform === 'win32'
    ? path.join('backend', '.venv', 'Scripts', 'python.exe')
    : path.join('backend', '.venv', 'bin', 'python')

export default defineConfig({
  testDir: './e2e',
  // One backend and one database are shared, and the rep screen lists every open
  // question, so tests run one at a time.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 90_000,
  // Long enough for the employee page's 3 s poll plus the rep-answer follow-up.
  expect: { timeout: 15_000 },
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: `http://127.0.0.1:${E2E_FRONTEND_PORT}`,
    locale: 'he-IL',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      // backend/tests/e2e/server.py: its own emptied database and the offline
      // scripted LLM, whatever .env says. Run from the repo root so .env is read
      // the same way the dev server reads it.
      command: `"${venvPython}" -m tests.e2e.server`,
      cwd: repoRoot,
      env: {
        PYTHONPATH: path.join(repoRoot, 'backend'),
        PYTHONIOENCODING: 'utf-8',
        E2E_BACKEND_PORT: String(E2E_BACKEND_PORT),
        E2E_REP_TOKEN,
      },
      url: `http://127.0.0.1:${E2E_BACKEND_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
    },
    {
      // The production bundle (what ships), served by vite preview with the same
      // /api proxy as the dev server.
      command: `npm run build && npm run preview -- --host 127.0.0.1 --port ${E2E_FRONTEND_PORT} --strictPort`,
      cwd: frontendDir,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${E2E_BACKEND_PORT}` },
      url: `http://127.0.0.1:${E2E_FRONTEND_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
})
