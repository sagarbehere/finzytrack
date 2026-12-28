import { defineConfig, devices } from '@playwright/test'

import { GALLERY_PORT, PREVIEW_PORT, printedPort, serverOrigin } from './e2e/harness/ports'

// Acceptance flows run in Chromium and WebKit (PROCESS.md §4, UI testing) against the built bundle, each worker with
// its own harness run (e2e/harness/fixtures.ts; S0030): every project is west of UTC, and one Chromium project is
// east of UTC for the after-midnight case (review:27 §1(d); ENGINEERING.md EP-10). The gallery projects (S0198) run
// e2e/gallery against the dev server's design gallery on its own port (the gallery is left out of the build); each
// spec answers the dev client's WebSocket itself (the harness refuses every real one). They check what only a real
// browser shows (toasts over a dialog). The perf project (S0242) is not here: its own config, playwright.perf.config.ts
// (`pnpm perf`), and the app projects ignore e2e/perf, so neither `pnpm e2e` nor a bare `playwright test` runs it.
// S0305 (BL-0481): no fixed port. Each server binds a port the kernel gives it (`--port 0`); scripts/e2e-serve.mjs
// asks it for its page until it answers (as the base's `url` probe did), then prints the port; the wait reads it
// into the run's environment, and the baseURLs follow (e2e/harness/ports.ts). Two runs never share a port.
process.env['TZ'] = 'America/Los_Angeles'
const west = { timezoneId: 'America/Los_Angeles', locale: 'en-US' }
// S1002 (BL-1002): under the heavy-run gate (scripts/heavy_gate.py), the slot's worker count; otherwise Playwright's
// own default (half the cores). A count on the command line (`--workers`) still wins.
const gatedWorkers = Number.parseInt(process.env['FT_HEAVY_WORKERS'] ?? '', 10)
const PREVIEW = serverOrigin(PREVIEW_PORT)
const GALLERY = serverOrigin(GALLERY_PORT)

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: true,
  retries: 0,
  ...(gatedWorkers > 0 ? { workers: gatedWorkers } : {}),
  // S1029: on CI (GitHub sets `CI`) a failed test keeps its trace, screenshot and video in `test-results/`, which each
  // shard of the frontend-e2e job uploads (S1050), so a failure seen only on the Linux runner can be read without
  // guessing; local runs record nothing extra
  use: {
    baseURL: PREVIEW,
    ...(process.env['CI']
      ? { trace: 'retain-on-failure', screenshot: 'only-on-failure', video: 'retain-on-failure' }
      : {}),
  },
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
    {
      command: 'pnpm build && node scripts/e2e-serve.mjs / preview --port 0 --strictPort',
      wait: { stdout: printedPort(PREVIEW_PORT) },
      reuseExistingServer: false,
    },
    {
      command: 'node scripts/e2e-serve.mjs /dev/gallery --port 0 --strictPort',
      wait: { stdout: printedPort(GALLERY_PORT) },
      reuseExistingServer: false,
    },
  ],
})
