// Types for scripts/keys-rule.mjs, so the rule's test can import it under the strict tsconfig.
import type { ESLint } from 'eslint'

export declare const REGISTRY_FILES: readonly string[]
export declare const LISTENER_FILES: readonly string[]
export declare const keysPlugin: ESLint.Plugin
