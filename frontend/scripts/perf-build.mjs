// The perf build's Vite settings (S0242, BL-0413; A-transactions.md B.1.13, T6). In the `perf` mode only
// (`vite build --mode perf`, `vite preview --mode perf`): the build's one input is `perf.html` (the perf specimen),
// written into its own folder under `node_modules/.cache/` (never `dist/`, which the desktop bundle ships as its
// `frontendDist`, and not a new ignored folder, which the push gate's ignored-code check would refuse). The preview's
// port is the command line's (`--port 0` in playwright.perf.config.ts: a port the kernel gives it, S0305, BL-0481;
// a port set here would win over it). The CSP header is the config's own `preview.headers`, unchanged. In every other
// mode the plugin adds nothing, so the app's build and preview are as before (tests/unit/app/perfBuild.test.ts).
import { fileURLToPath } from 'node:url'

export const PERF_MODE = 'perf'
export const PERF_ENTRY = fileURLToPath(new URL('../perf.html', import.meta.url))
export const PERF_OUT_DIR = fileURLToPath(new URL('../node_modules/.cache/ft-perf-build', import.meta.url))

export function perfBuild() {
  return {
    name: 'ft-perf-build',
    config(config, env) {
      if (env.mode !== PERF_MODE) return null
      // an `--outDir` given on the command line wins (the build check in tests/unit/app/galleryBuild.test.ts)
      const outDir = config.build?.outDir ?? PERF_OUT_DIR
      return { build: { outDir, emptyOutDir: true, rolldownOptions: { input: PERF_ENTRY } } }
    },
  }
}
