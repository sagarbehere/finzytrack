import { defineConfig, devices } from '@playwright/test'

import { PREVIEW_PORT, serverOrigin } from '../ports'

// A nested run that e2e/harness.spec.ts starts to prove that a problem left at the end of a test fails it (S0030).
// Its tests leak on purpose, so they live outside the main run's test match (`*.spec.ts`).
export default defineConfig({
  testDir: '.',
  testMatch: '*.selftest.ts',
  retries: 0,
  reporter: 'line',
  outputDir: process.env['FT_SELFTEST_OUT'] ?? 'test-results',
  // no server of its own: each test routes what it loads, on the main run's preview origin (S0305: the port that run's
  // server printed, inherited from the test that starts this run)
  use: { baseURL: serverOrigin(PREVIEW_PORT) },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], timezoneId: 'America/Los_Angeles' } }],
})
