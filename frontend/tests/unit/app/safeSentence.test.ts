// [BL-0092] [L9-14] Where "Your ledger files are safe." appears (S0203 fix round 2; the owner, 2026-12-01: "Batch 5
// screens only (Recommended)"). The batch 5 read-error places (ErrorState, the stale strip, the error dialog) add it from
// `data_safe`; every other screen keeps its base 3e7cd324 wording: the boot and switch problem screens show it only for
// the workspace problems whose server words said it then (`ENGINE_UNAVAILABLE {stopped_often, app_folder_missing}`),
// and the toasts, the switch's and quit's strips and the switcher list never add it. Must not pass: the sentence added on
// a non-batch-5 screen for a `data_safe: true` code; the sentence dropped where the base had it.
import { afterEach, describe, expect, it } from 'vitest'
import { effectScope, nextTick } from 'vue'

import { decodeError } from '../../../src/api/errors'
import { serverErrorClasses } from '../../../src/api/generated/errors.gen'
import type { BootData, SwitchData } from '../../../src/api/schemas'
import { bootView } from '../../../src/app/boot/view'
import { createErrorSink } from '../../../src/app/errors'
import { showErrors } from '../../../src/app/errors/present'
import { switcherView } from '../../../src/app/shell/switcher'
import { bootProblemScreen, switchShell } from '../../../src/app/switch/view'
import { dismissAllToasts, toastEntries } from '../../../src/components/app/useToasts'
import { readyAnswer } from '../fixtures/boot'
import { switchAnswers as S } from '../fixtures/switch'

const SAFE = 'Your ledger files are safe.'
const NEXT = 'Do the next thing.'

/** Every `data_safe: true` code the verifier named, and the engine reasons; the two the base said it for last. */
const NOT_BEFORE: readonly [string, string | null][] = [
  ['OPEN_UNDER_WAY', null],
  ['SWITCH_BROKEN', null],
  ['VALIDATION_FAILED', null],
  ['LEDGER_CHANGING', null],
  ['WS_CONFIG_INVALID', null],
  ['NEWER_WORKSPACE', null],
  ['NEWER_APP_STATE', null],
  ['WORKSPACE_NOT_OPENED', 'encrypted'],
  ['ENGINE_STOPPED', 'crashed'],
  ['ENGINE_STOPPED', 'killed_by_system'],
  ['ENGINE_UNAVAILABLE', 'cannot_start'],
  ['ENGINE_UNAVAILABLE', 'incompatible'],
  ['ENGINE_UNAVAILABLE', 'closing'],
]
const SAID_BEFORE: readonly [string, string][] = [
  ['ENGINE_UNAVAILABLE', 'stopped_often'],
  ['ENGINE_UNAVAILABLE', 'app_folder_missing'],
]

const problemOf = (code: string, reason: string | null) => ({
  code,
  message: 'Something did not happen.',
  data_safe: true,
  next_step: NEXT,
  retryable: false,
  cause: 'Because.',
  details: reason === null ? null : { reason },
})

function bootWith(problem: ReturnType<typeof problemOf>): BootData {
  const workspace = readyAnswer.workspace
  if (workspace === null) throw new Error('fixture')
  return { ...readyAnswer, workspace: { ...workspace, phase: 'NOT_OPENED', problem } } as unknown as BootData
}

function switchWith(problem: ReturnType<typeof problemOf>): SwitchData {
  const base = S.NOT_OPENED
  const end = base.end
  if (end?.workspace == null) throw new Error('fixture')
  return { ...base, end: { ...end, workspace: { ...end.workspace, problem } } } as unknown as SwitchData
}

/** The next step the boot screen, the boot's problem card and the switch's problem screen show. */
function shown(problem: ReturnType<typeof problemOf>): string[] {
  const boot = bootView(bootWith(problem))
  const card = bootProblemScreen(bootWith(problem))
  const sw = switchShell(switchWith(problem), false)
  if (boot.kind !== 'problem' || card === null || sw.kind !== 'screen' || sw.screen.kind !== 'problem')
    throw new Error('not a problem screen')
  return [boot.nextStep, card.nextStep ?? '', sw.screen.problem.nextStep ?? '']
}

const envelope = (code: string, reason: string | null) =>
  decodeError(409, {
    error: {
      code,
      class: serverErrorClasses[code as keyof typeof serverErrorClasses],
      message: 'Something did not happen.',
      data_safe: true,
      next_step: NEXT,
      issues: [],
      retryable: false,
      retry_after_ms: null,
      details: reason === null ? null : { reason },
      correlation_id: 'r1',
    },
    meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
  })

afterEach(() => {
  dismissAllToasts()
})

describe('[BL-0092] the boot and switch problem screens keep the base wording', () => {
  it.each(NOT_BEFORE)('%s %s: the next step as the server gave it, no safe sentence (as at base)', (code, reason) => {
    for (const text of shown(problemOf(code, reason))) {
      expect(text).toBe(NEXT)
      expect(text).not.toContain(SAFE)
    }
  })

  it.each(SAID_BEFORE)('%s %s: the safe sentence, where the base words had it', (code, reason) => {
    for (const text of shown(problemOf(code, reason))) expect(text).toBe(`${SAFE} ${NEXT}`)
  })

  it("the boot's own engine problem never says it (data_safe false at boot, as at base)", () => {
    const boot = {
      ...readyAnswer,
      engine: { ...problemOf('ENGINE_UNAVAILABLE', 'stopped_often'), data_safe: false },
    } as unknown as BootData
    const view = bootView(boot)
    expect(view.kind === 'problem' ? view.nextStep : '').toBe(NEXT)
  })
})

describe('[BL-0352] toasts and the switcher list never add it', () => {
  it.each([...NOT_BEFORE, ...SAID_BEFORE])('%s %s', async (code, reason) => {
    const sink = createErrorSink()
    const scope = effectScope()
    scope.run(() => {
      showErrors(sink)
    })
    const error = envelope(code, reason)
    expect(error.code).toBe(code) // a real server answer, not a client code
    sink.present(error)
    await nextTick()
    expect(toastEntries.value).toHaveLength(1)
    for (const t of toastEntries.value) expect(t.body).toBe(NEXT)
    expect(switcherView(undefined, error, false)).toEqual({ kind: 'failed', message: error.message, nextStep: NEXT })
    scope.stop()
  })
})
