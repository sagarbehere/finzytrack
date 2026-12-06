// Types for scripts/dev-launch.mjs, so vite.config.ts and the plugin's test can import it under the strict tsconfig.
import type { Plugin } from 'vite'

export declare const PORT_VAR: 'FT_DEV_SIDECAR_PORT'
export declare const TOKEN_VAR: 'FT_DEV_SHELL_TOKEN'
export declare const UI_PORT_VAR: 'FT_DEV_VITE_PORT'
export declare function devLaunch(
  env?: Record<string, string | undefined>,
  print?: (line: string) => void,
): Plugin | null
