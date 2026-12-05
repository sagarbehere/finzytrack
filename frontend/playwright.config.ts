import { defineConfig, devices } from '@playwright/test'

// Acceptance flows run in Chromium and WebKit (PROCESS.md §4, UI testing) against the built bundle, each worker with
// its own harness run (e2e/harness/fixtures.ts; S0030): every project is west of UTC, and one Chromium project is
// east of UTC for the after-midnight case (review:27 §1(d); ENGINEERING.md EP-10). The gallery projects (S0198) run
// e2e/gallery against the dev server's design gallery on its own port (the gallery is left out of the build); each
// spec answers the dev client's WebSocket itself (the harness refuses every real one). They check what only a real
// browser shows (toasts over a dialog). The perf project (S0242) is not here: its own config, playwright.perf.config.ts
// (`pnpm perf`), and the app projects ignore e2e/perf, so neither `pnpm e2e` nor a bare `playwright test` runs it.
process.env['TZ'] = 'America/Los_Angeles'
const west = { timezoneId: 'America/Los_Angeles', locale: 'en-US' }
const GALLERY_PORT = 5299
const GALLERY = `http://localhost:${String(GALLERY_PORT)}`

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: true,
  retries: 0,
  use: { baseURL: 'http://localhost:4173' },
  projects: [
    { name: 'chromium', testIgnore: ['gallery/**', 'perf/**'], use: { ...devices['Desktop Chrome'], ...west } },
    { name: 'webkit', testIgnore: ['gallery/**', 'perf/**'], use: { ...devices['Desktop Safari'], ...west } },
    {
      name: 'chromium-kolkata',
      testIgnore: ['gallery/**', 'perf/**'],
      use: { ...devices['Desktop Chrome'], timezoneId: 'Asia/Kolkata', locale: 'en-US' },
    },
    {
      name: 'gallery-chromium',
      testDir: 'e2e/gallery',
      testIgnore: '**/*.east.spec.ts',
      use: { ...devices['Desktop Chrome'], ...west, baseURL: GALLERY },
    },
    {
      name: 'gallery-webkit',
      testDir: 'e2e/gallery',
      testIgnore: '**/*.east.spec.ts',
      use: { ...devices['Desktop Safari'], ...west, baseURL: GALLERY },
    },
    // S0227 fix round 1 (verifier V9): the gallery's date flows east of UTC, after midnight there (`*.east.spec.ts`)
    {
      name: 'gallery-kolkata',
      testDir: 'e2e/gallery',
      testMatch: '**/*.east.spec.ts',
      use: { ...devices['Desktop Chrome'], timezoneId: 'Asia/Kolkata', locale: 'en-US', baseURL: GALLERY },
    },
  ],
  webServer: [
    { command: 'pnpm build && pnpm preview', url: 'http://localhost:4173', reuseExistingServer: false },
    {
      command: `pnpm exec vite --port ${String(GALLERY_PORT)} --strictPort`,
      url: `${GALLERY}/dev/gallery`,
      reuseExistingServer: false,
    },
  ],
})
