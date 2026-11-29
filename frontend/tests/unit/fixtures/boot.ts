// Answers of `GET /api/boot` for the unit tests and the acceptance flows that cannot reach a state through the
// harness's sidecar (S0175). Typed by the generated contract, so a changed schema fails the type gate here. The texts
// are the backend's for these cases (app.api.boot, app.boot.text; S0173), copied so a test can tell the server's words
// apart from any text of the frontend's; the frontend never words a boot problem itself.
import type { BootData } from '../../../src/api/schemas'

type Problem = NonNullable<NonNullable<BootData['workspace']>['problem']>
type EngineProblem = NonNullable<BootData['engine']>

const PATH = '/srv/ledgers/Household books'
const workspace = (problem: Problem | null): NonNullable<BootData['workspace']> => ({
  name: 'Household books',
  path: PATH,
  phase: problem === null ? 'READY' : problem.code,
  problem,
})
const app = (phase: BootData['app']['phase']): BootData['app'] => ({ phase, version: '0.4.0.dev0' })

export const recoveringAnswer: BootData = { app: app('RECOVERING'), workspace: null, engine: null }
export const readyAnswer: BootData = { app: app('APP_READY'), workspace: workspace(null), engine: null }

export const engineProblem: EngineProblem = {
  code: 'ENGINE_UNAVAILABLE',
  message: 'The ledger engine could not start.',
  data_safe: false,
  next_step: 'Press Retry. If it keeps failing, reinstall Finzytrack.',
  retryable: true,
  cause:
    'Finzytrack checks for unfinished saves before it opens a workspace, and it needs the ledger engine for that. No workspace opens until the engine works.',
  details: { reason: 'cannot_start' },
}

const notChecked: Problem = {
  code: 'RECOVERY_BLOCKED',
  message: 'Finzytrack cannot open this workspace yet: it could not check for unfinished saves.',
  data_safe: false,
  next_step: 'Press Retry. If it keeps failing, reinstall Finzytrack.',
  retryable: true,
  cause: 'Finzytrack could not check for unfinished saves, so no workspace opens yet. Press Retry.',
  details: { reason: 'not_listed', path: '/srv/finzytrack/journal', workspace: null },
}

export const bootAnswers = {
  NO_WORKSPACE: { app: app('NO_WORKSPACE'), workspace: null, engine: null },
  LEDGER_UNAVAILABLE: {
    app: app('APP_READY'),
    workspace: workspace({
      code: 'LEDGER_UNAVAILABLE',
      message: 'Finzytrack cannot open this workspace.',
      data_safe: false,
      next_step:
        'Check that the folder is still there and its drive is connected, then press Retry. If you moved the folder, choose its new place.',
      retryable: true,
      cause: `The folder ${PATH} is not there. It may have been moved or deleted, or its drive is not connected.`,
      details: { reason: 'folder_missing', path: PATH, errno: null },
    }),
    engine: null,
  },
  WS_CONFIG_INVALID: {
    app: app('APP_READY'),
    workspace: workspace({
      code: 'WS_CONFIG_INVALID',
      message: 'Finzytrack cannot open this workspace because its workspace file is damaged.',
      data_safe: true,
      next_step: 'Put back the file .finzytrack/workspace.json from a backup, or open another workspace.',
      retryable: false,
      cause: `Finzytrack cannot read the file ${PATH}/.finzytrack/workspace.json.`,
      details: { reason: 'not-json', path: `${PATH}/.finzytrack/workspace.json`, field: null },
    }),
    engine: null,
  },
  NEWER_WORKSPACE: {
    app: app('APP_READY'),
    workspace: workspace({
      code: 'NEWER_WORKSPACE',
      message: 'This workspace was set up by a newer version of Finzytrack.',
      data_safe: true,
      next_step: 'Update Finzytrack to open it, or open another workspace.',
      retryable: false,
      cause: null,
      details: { format: 2, min_reader: 2 },
    }),
    engine: null,
  },
  RECOVERY_BLOCKED: {
    app: app('APP_READY'),
    workspace: workspace({
      code: 'RECOVERY_BLOCKED',
      message: 'Finzytrack cannot open this workspace yet: a change that was not finished could not be undone.',
      data_safe: false,
      next_step: 'Read the details, then press Retry.',
      retryable: true,
      cause:
        'Finzytrack could not undo an unfinished save in Household books. Plug in the drive that held your ledger, then press Retry.',
      details: { reason: 'failed', path: `${PATH}/main.beancount`, workspace: 'household' },
    }),
    engine: null,
  },
  ENGINE_UNAVAILABLE: { app: app('APP_READY'), workspace: workspace(notChecked), engine: engineProblem },
} satisfies Record<string, BootData>
