import { readFileSync } from 'node:fs'

import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

import { devLaunch } from './scripts/dev-launch.mjs'
import { perfBuild } from './scripts/perf-build.mjs'

// BL-0032 (ADR-0040): the desktop window's CSP is also the preview server's header, so the acceptance harness loads
// the page under the shipped policy. The dev server sends none: hot reload injects inline styles and opens a
// WebSocket, and dev is not shipped.
const tauri = JSON.parse(readFileSync(new URL('../shell/src-tauri/tauri.conf.json', import.meta.url), 'utf8')) as {
  app: { security: { csp: string } }
}

// S0216 (BL-0380): inert unless scripts/dev_launch.py started this Vite (scripts/dev-launch.mjs says what it does then)
// S0242 (BL-0413): inert unless the mode is `perf` (the perf specimen's build and preview; scripts/perf-build.mjs)
export default defineConfig({
  plugins: [vue(), tailwindcss(), devLaunch(), perfBuild()],
  build: { target: 'safari17' },
  preview: { headers: { 'Content-Security-Policy': tauri.app.security.csp } },
  test: {
    environment: 'happy-dom',
    include: ['tests/unit/**/*.test.ts'],
    // S0193 (BL-0346): a temp folder per run; a run that leaves an entry in it fails (tests/tempGuard.ts).
    globalSetup: ['tests/tempGuard.ts'],
    // S0181: no fixed per-test or per-hook limit (0 is "none"): under load a slow test is not a failure. A hang is
    // caught by the gate timer's relative hang detector around the whole run (PROCESS.md §6; tests/unit/gates.test.ts).
    testTimeout: 0,
    hookTimeout: 0,
  },
})
