// Answers of `GET /api/switch` and `GET /api/app/quiesce` for the unit tests and the acceptance flows that cannot
// reach a state through the harness's sidecar (S0195). They are the backend's own answers, written to
// switch-answers.json and quit-answers.json from the routes' wording and held equal to it by
// `backend/tests/api/test_switch_fixtures.py` and `test_quit_fixtures.py`, so the frontend never words a server text.
import { readFileSync } from 'node:fs'
import path from 'node:path'

import type { QuitData, SwitchData } from '../../../src/api/schemas'

type SwitchState =
  | 'IDLE'
  | 'ASSESSING'
  | 'CLOSING'
  | 'CLOSING_FINISHING'
  | 'RECOVERING_QUEUED'
  | 'RECOVERING_RUNNING'
  | 'OPENING'
  | 'OPENED'
  | 'OPENED_KEPT'
  | 'STAYED'
  | 'CANCELLED'
  | 'NOT_OPENED'
  | 'NOT_OPENED_FROM_NONE'
  | 'NEEDS_USER'
  | 'BLOCKED'
  | 'BLOCKED_REFUSED'
  | 'BLOCKED_UNKNOWN'
  | 'BLOCKED_AT_NEEDS_USER'
  | 'BROKEN'

type QuitState =
  | 'IDLE'
  | 'FINISHING_SAVE'
  | 'FINISHING_SAVE_CHANGED'
  | 'ANYWAY_CHANGED'
  | 'FINISHING_WAITING'
  | 'FINISHING_RECOVERY'
  | 'DONE'

const read = (name: string): unknown => JSON.parse(readFileSync(path.join(import.meta.dirname, name), 'utf8'))

export const switchAnswers = read('switch-answers.json') as Record<SwitchState, SwitchData>
export const quitAnswers = read('quit-answers.json') as Record<QuitState, QuitData>
