// Types for scripts/perf-build.mjs, so vite.config.ts and playwright.perf.config.ts can import it under the strict
// tsconfig.
import type { Plugin } from 'vite'

export declare const PERF_MODE: 'perf'
export declare const PERF_PORT: 4199
export declare const PERF_ENTRY: string
export declare const PERF_OUT_DIR: string
export declare function perfBuild(): Plugin
