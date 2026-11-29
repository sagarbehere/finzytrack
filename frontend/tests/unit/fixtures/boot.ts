// Answers of `GET /api/boot` for the unit tests and the acceptance flows that cannot reach a state through the
// harness's sidecar (S0175). They are the backend's own answers, written to boot-answers.json from the route and held
// equal to it by `backend/tests/api/test_boot_fixtures.py` (S0175 verifier F6), so the frontend never words a boot
// problem itself and a test can tell the server's words apart from any text of the frontend's.
import { readFileSync } from 'node:fs'
import path from 'node:path'

import type { BootData } from '../../../src/api/schemas'

type State =
  | 'RECOVERING'
  | 'READY'
  | 'NO_WORKSPACE'
  | 'LEDGER_UNAVAILABLE'
  | 'WS_CONFIG_INVALID'
  | 'NEWER_WORKSPACE'
  | 'RECOVERY_BLOCKED'
  | 'ENGINE_UNAVAILABLE'
  | 'APP_CONFIG_INVALID'
  | 'NEWER_APP_STATE'
  | 'APP_CONFIG_UNREADABLE'

const all = JSON.parse(readFileSync(path.join(import.meta.dirname, 'boot-answers.json'), 'utf8')) as Record<
  State,
  BootData
>

export const recoveringAnswer: BootData = all.RECOVERING
export const readyAnswer: BootData = all.READY

/** Every answer that ends the boot without opening the shell. */
export const bootAnswers = {
  NO_WORKSPACE: all.NO_WORKSPACE,
  LEDGER_UNAVAILABLE: all.LEDGER_UNAVAILABLE,
  WS_CONFIG_INVALID: all.WS_CONFIG_INVALID,
  NEWER_WORKSPACE: all.NEWER_WORKSPACE,
  RECOVERY_BLOCKED: all.RECOVERY_BLOCKED,
  ENGINE_UNAVAILABLE: all.ENGINE_UNAVAILABLE,
  // S0183 (BL-0341): a refused workspace registry, the app's own phase
  APP_CONFIG_INVALID: all.APP_CONFIG_INVALID,
  NEWER_APP_STATE: all.NEWER_APP_STATE,
  APP_CONFIG_UNREADABLE: all.APP_CONFIG_UNREADABLE,
}

const engine = all.ENGINE_UNAVAILABLE.engine
if (engine === null) throw new Error('boot-answers.json: ENGINE_UNAVAILABLE has no engine problem')
export const engineProblem: NonNullable<BootData['engine']> = engine
