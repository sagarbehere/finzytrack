// Types for sfc-script-cap.mjs (S1049).
import type { ESLint } from 'eslint'

export declare const SCRIPT_CAP: number
export declare const SCRIPT_EXEMPT: Readonly<Record<string, number>>
export declare function scriptLengths(text: string): number[]
export declare const capPlugin: ESLint.Plugin
