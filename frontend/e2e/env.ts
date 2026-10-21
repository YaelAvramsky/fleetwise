// Shared by playwright.config.ts (which passes them to the servers) and the tests.
// Ports differ from the dev servers (8000/5173), so a running dev setup is never
// reused by mistake - Playwright fails fast if one of these ports is taken.
export const E2E_BACKEND_PORT = 8100
export const E2E_FRONTEND_PORT = 5180
export const E2E_REP_TOKEN = 'e2e-rep-token'
