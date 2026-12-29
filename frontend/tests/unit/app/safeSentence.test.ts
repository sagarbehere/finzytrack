// [BL-0092] [L9-14] Where "Your ledger files are safe." appears (S0203 fix round 2; the owner, 2026-12-01: "Batch 5
// screens only (Recommended)"). The batch 5 read-error places (ErrorState, the stale strip, the error dialog) add it from
// `data_safe`; every other screen keeps its base 3e7cd324 wording: the boot and switch problem screens show it only for
// the workspace problems whose server words said it then (`ENGINE_UNAVAILABLE {stopped_often, app_folder_missing}`),
// and the toasts, the switch's and quit's strips and the switcher list never add it. Must not pass: the sentence added on
// a non-batch-5 screen for a `data_safe: true` code; the sentence dropped where the base had it.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, effectScope, h, nextTick, shallowRef, type App } from 'vue'

import { decodeError } from '../../../src/api/errors'
import { serverErrorClasses } from '../../../src/api/generated/errors.gen'
import type { BootData, SwitchData } from '../../../src/api/schemas'
import { bootView } from '../../../src/app/boot/view'
import { createErrorSink } from '../../../src/app/errors'
import { showErrors } from '../../../src/app/errors/present'
import { switcherView } from '../../../src/app/shell/switcher'
import { bootProblemScreen, switchShell } from '../../../src/app/switch/view'
import ErrorHost from '../../../src/components/app/ErrorHost.vue'
import ErrorState from '../../../src/components/app/ErrorState.vue'
import QueryState from '../../../src/components/app/QueryState.vue'
import { provideTimeZone } from '../../../src/components/app/timeZone'
import { closeErrorDialog, showErrorDialog } from '../../../src/components/app/useErrorDialog'
import { useQueryState } from '../../../src/components/app/useQueryState'
import { dismissAllToasts, toastEntries } from '../../../src/components/app/useToasts'
import { readyAnswer } from '../fixtures/boot'
import { switchAnswers as S } from '../fixtures/switch'
import { outcomeOf } from '../../../src/app/gallery/errorOutcome'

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
      outcome: outcomeOf(code), // S1052: the server's outcome for the code
    },
    meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
  })

afterEach(() => {
  dismissAllToasts()
})

/** The app's time zone port (BL-1048): the stale strip writes the time it was read in it. */
const ZONE = {
  plugins: [
    {
      install: (app: App) => {
        provideTimeZone(app, () => 'UTC')
      },
    },
  ],
}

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

// ---- the batch 5 side: ErrorState, the stale strip (with and without Try again) and the error dialog add the sentence
// from the server's flag, with the server's own words (S0203 round 2, V2-1; the owner, 2026-12-01: "Fix code, one more
// round (Recommended)").

const server = (code: string, message: string, nextStep: string, dataSafe: boolean, retryable: boolean) =>
  decodeError(503, {
    error: {
      code,
      class: serverErrorClasses[code as keyof typeof serverErrorClasses],
      message,
      data_safe: dataSafe,
      next_step: nextStep,
      issues: [],
      retryable,
      retry_after_ms: null,
      details: code === 'ENGINE_STOPPED' ? { reason: 'crashed' } : null,
      correlation_id: 'r1',
      outcome: outcomeOf(code), // S1052: the server's outcome for the code
    },
    meta: { request_id: 'r1', workspace_id: null, ledger_version: null, config_version: null },
  })
// The registry's words (backend app.platform.errors.registry), as the server sends them.
const STOPPED = () =>
  server(
    'ENGINE_STOPPED',
    'The ledger engine stopped while working on this.',
    'Try again. If it happens again, copy the diagnostics and report a problem.',
    true,
    true,
  )
const NOT_READY = () =>
  server(
    'WORKSPACE_NOT_READY',
    'This workspace is still getting ready.',
    'Wait a moment and try again. If you were saving a change, preview it again.',
    true,
    true,
  )
const CHANGED = () =>
  server(
    'LEDGER_EXTERNALLY_CHANGED',
    'Your ledger changed after this preview, so Finzytrack did not save your change.',
    'Review it again.',
    true,
    false,
  )
const NOT_SAFE_RETRY = () =>
  server(
    'LEDGER_UNAVAILABLE',
    'Finzytrack cannot open this workspace.',
    'Read the details, then press Retry or choose the folder of your workspace.',
    false,
    true,
  )
const INTERNAL = () =>
  server(
    'INTERNAL',
    'Something went wrong inside Finzytrack.',
    'Copy the diagnostics and report a problem.',
    false,
    false,
  )

const mounted: VueWrapper[] = []
afterEach(() => {
  closeErrorDialog()
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

/** A page whose data is on screen and whose re-read failed with `error` (the stale strip). */
async function strip(error: unknown): Promise<string> {
  const q = {
    data: shallowRef<readonly string[] | undefined>(['Assets:Bank']),
    error: shallowRef<unknown>(null),
    isFetching: shallowRef(false),
    dataUpdatedAt: shallowRef(1_796_135_520_000),
    errorUpdatedAt: shallowRef(0),
    refetch: () => Promise.resolve(),
  }
  const page = defineComponent({
    setup() {
      const state = useQueryState<readonly string[]>(q)
      return () =>
        h(
          QueryState<readonly string[]>,
          { state, noun: 'accounts', columns: 1 },
          {
            head: () => h('tr', [h('th', 'Account')]),
            empty: () => null,
            default: ({ data }: { data: readonly string[] }) => data.map((r) => h('tr', { key: r }, [h('td', r)])),
          },
        )
    },
  })
  mounted.push(mount(page, { attachTo: document.body, global: ZONE }))
  q.error.value = error
  await nextTick()
  return document.querySelector('[role="alert"]')?.textContent.replace(/\s+/g, ' ').trim() ?? ''
}

describe('[L9-14] [BL-0092] the batch 5 places add the sentence from the flag', () => {
  it('the stale strip with Try again (retryable, data_safe): the sentence after the lead', async () => {
    const text = await strip(STOPPED())
    expect(text).toMatch(
      /^Could not update the accounts\. Showing what was read at \d\d:\d\d\. Your ledger files are safe\.$/,
    )
    expect([...document.querySelectorAll('button')].map((b) => b.textContent.trim())).toEqual(['Try again'])
  })

  it('the stale strip with Try again and another data_safe code (WORKSPACE_NOT_READY)', async () => {
    expect(await strip(NOT_READY())).toContain(SAFE)
  })

  it('the stale strip with Try again, data_safe false: no sentence', async () => {
    const text = await strip(NOT_SAFE_RETRY())
    expect(text).not.toContain(SAFE)
  })

  it('the stale strip without Try again (data_safe): the server words with the sentence before the next step', async () => {
    const text = await strip(CHANGED())
    expect(text).toContain(
      'Your ledger changed after this preview, so Finzytrack did not save your change. Your ledger files are safe. Review it again.',
    )
  })

  it('the stale strip without Try again, data_safe false: no sentence', async () => {
    const text = await strip(INTERNAL())
    expect(text).toContain('Something went wrong inside Finzytrack. Copy the diagnostics and report a problem.')
    expect(text).not.toContain(SAFE)
  })

  it('ErrorState: the sentence exactly with the flag', () => {
    mounted.push(mount(ErrorState, { props: { error: STOPPED(), at: null }, attachTo: document.body }))
    expect(document.querySelector('[role="alert"]')?.textContent).toContain(SAFE)
    document.body.innerHTML = ''
    mounted.push(mount(ErrorState, { props: { error: INTERNAL(), at: null }, attachTo: document.body }))
    expect(document.querySelector('[role="alert"]')?.textContent).not.toContain(SAFE)
  })

  it('the error dialog: the sentence exactly with the flag', async () => {
    mounted.push(mount(ErrorHost, { attachTo: document.body }))
    showErrorDialog(CHANGED())
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain(`${SAFE} Review it again.`)
    closeErrorDialog()
    await flushPromises()
    showErrorDialog(INTERNAL())
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')?.textContent).not.toContain(SAFE)
  })
})
