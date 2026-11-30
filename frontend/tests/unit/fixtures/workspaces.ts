// Answers of `GET /api/workspaces` for the unit tests and the acceptance flows that cannot reach a state through the
// harness's sidecar (S0196). They are the backend's own answers, written to workspaces-answers.json from the route's
// wording and held equal to it by `backend/tests/api/test_workspaces_fixtures.py`, so the frontend never words a
// server text (the status words, the app problem's words).
import { readFileSync } from 'node:fs'
import path from 'node:path'

import type { WorkspacesData } from '../../../src/api/schemas'

type WorkspacesState = 'FOUR' | 'NONE_OPEN' | 'EMPTY' | 'APP_PROBLEM'

const read = (name: string): unknown => JSON.parse(readFileSync(path.join(import.meta.dirname, name), 'utf8'))

export const workspacesAnswers = read('workspaces-answers.json') as Record<WorkspacesState, WorkspacesData>
