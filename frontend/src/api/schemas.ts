// The contract's schemas the rest of the app names (ADR-0038): only src/api reads api/generated (INV-12's layer map).
import type { components } from './generated/openapi'

/** The answer of `GET /api/boot` (S0173): the app's phase, the workspace the boot was asked to open, an engine problem. */
export type BootData = components['schemas']['BootData']
