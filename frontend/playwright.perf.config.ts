import { defineConfig, devices } from '@playwright/test'

import type { HarnessOptions } from './e2e/harness/fixtures'

import { PERF_PORT, printedPort, serverOrigin } from './e2e/harness/ports'

// The perf project (S0242, BL-0413; A-transactions.md B.1.13): P5-P7 on the production-built perf specimen, run by the
// integrator only, on a quiet machine (`pnpm perf`). Its own config, so `pnpm e2e` and a bare `playwright test` never
// list it (tests/unit/app/perfBuild.test.ts), and the push gate runs no Playwright. Chromium only; one worker, so no
// two measurements share the machine; no per-test time limit (the owner: no fixed time budgets; each scroll loop has
// a step cap that ends a run making no progress). The web server builds the specimen (`vite build --mode perf`, into
// its own folder) and serves it with `vite preview --mode perf` with the app's CSP header, on a port the kernel gives
// it (S0305, BL-0481: `--port 0`, the printed port read into the run's environment; e2e/harness/ports.ts).
const PERF = serverOrigin(PERF_PORT)

export default defineConfig<object, HarnessOptions>({
  testDir: 'e2e/perf',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  fullyParallel: false,
  timeout: 0,
  reporter: 'list',
  projects: [
    {
      name: 'perf',
      // the browser's own clock: the harness's fixed clock would fake `performance.now`, frames and timers
      use: {
        ...devices['Desktop Chrome'],
        timezoneId: 'America/Los_Angeles',
        locale: 'en-US',
        baseURL: PERF,
        realClock: true,
      },
    },
  ],
  webServer: {
    command:
      'pnpm exec vite build --mode perf --logLevel warn && node scripts/e2e-serve.mjs /perf.html preview --mode perf --port 0 --strictPort',
    wait: { stdout: printedPort(PERF_PORT) },
    reuseExistingServer: false,
  },
})
