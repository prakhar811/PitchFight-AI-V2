import { defineConfig, devices } from '@playwright/test'

// Local-only E2E config. Both servers must already be running:
//   backend:  python -m scripts.run_e2e_backend               (from backend/)
//   frontend: npm run dev                                       (from frontend/)
// See docs/Design/PHASE_17_COMPLETE.md for the full local E2E checklist.
// Deliberately does not use webServer auto-start: the backend needs
// Postgres/Mongo/Redis already up (docker-compose), which this config has
// no business orchestrating.
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
