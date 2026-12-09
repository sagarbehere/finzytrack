// [L9-13] [L8.M-15] [L2-05] [BL-0352] The error path shows its errors as toasts and in the error dialog
// (ARCHITECTURE.md §6.4; S0198; S0203: modal-class errors open the error dialog, the owner's pick E8a, 2026-12-01; with
// no dialog host, or another error open, they show as error toasts that stay, in the error's own words). Every error the sink records is shown once, in its own words (what happened, then the next step), and stays
// until dismissed (D4b: errors stay). The same error again is the same toast with its count. Errors a screen shows
// itself (a query with `meta.errors: 'state'`, the boot's) never reach the sink.
import { afterEach, describe, expect, it } from 'vitest'
import { effectScope, nextTick } from 'vue'

import { clientError } from '../../../src/api/errors'
import { createErrorSink, NOTICE_HISTORY } from '../../../src/app/errors'
import { showErrors } from '../../../src/app/errors/present'
import {
  claimErrorHost,
  closeErrorDialog,
  openDialogError,
  releaseErrorHost,
} from '../../../src/components/app/useErrorDialog'
import { dismissAllToasts, toastEntries } from '../../../src/components/app/useToasts'

const scopes: ReturnType<typeof effectScope>[] = []
afterEach(() => {
  for (const s of scopes.splice(0)) s.stop()
  dismissAllToasts()
})

function wired() {
  const sink = createErrorSink()
  const scope = effectScope()
  scopes.push(scope)
  scope.run(() => {
    showErrors(sink)
  })
  return sink
}

const shown = () =>
  toastEntries.value.map((t) => ({ tone: t.tone, title: t.title, body: t.body, count: t.count, sticky: t.sticky }))

describe('[L9-13] errors become toasts', () => {
  it('a toast-class error shows as an error toast in its own words, and stays', async () => {
    const sink = wired()
    sink.present(clientError('CLIENT_NETWORK'))
    await nextTick()
    expect(shown()).toEqual([
      {
        tone: 'error',
        title: 'Finzytrack could not get an answer from its server.',
        body: 'Check that Finzytrack is still running, then try again.',
        count: 1,
        sticky: true,
      },
    ])
  })

  it('a modal-class error (internal) with no dialog host shows as an error toast that stays', async () => {
    const sink = wired()
    sink.present(new Error('a bug')) // not an AppError: CLIENT_UNEXPECTED, class internal
    await nextTick()
    expect(shown()).toEqual([
      {
        tone: 'error',
        title: 'Something went wrong in Finzytrack.',
        body: 'Quit Finzytrack and open it again. If it happens again, report a problem.',
        count: 1,
        sticky: true,
      },
    ])
  })

  it('a cancelled request shows nothing', async () => {
    const sink = wired()
    sink.present(clientError('CLIENT_ABORTED'))
    await nextTick()
    expect(shown()).toEqual([])
  })

  it('[L8.M-15] the same failure again is the same toast, counted, even once the history ring is full', async () => {
    const sink = wired()
    for (let i = 0; i < NOTICE_HISTORY + 3; i += 1) {
      sink.present(clientError('CLIENT_NETWORK'))
      await nextTick()
    }
    // v0.3 re-showed a toast only when its list grew, so once the list stopped growing nothing showed again
    expect(shown().map((t) => t.count)).toEqual([NOTICE_HISTORY + 3])
  })

  it('two failures in one tick are both shown', async () => {
    const sink = wired()
    sink.present(clientError('CLIENT_NETWORK'))
    sink.present(clientError('CLIENT_DECODE'))
    await nextTick()
    expect(shown().map((t) => t.title)).toEqual([
      'Finzytrack received an answer it could not read.',
      'Finzytrack could not get an answer from its server.',
    ])
  })

  it('errors recorded before the wiring are not shown again (they were the history, not news)', async () => {
    const sink = createErrorSink()
    sink.present(clientError('CLIENT_NETWORK'))
    const scope = effectScope()
    scopes.push(scope)
    scope.run(() => {
      showErrors(sink)
    })
    await nextTick()
    expect(shown()).toEqual([])
    sink.present(clientError('CLIENT_DECODE')) // news: only it shows
    await nextTick()
    expect(shown().map((t) => t.title)).toEqual(['Finzytrack received an answer it could not read.'])
  })
})

describe('[BL-0352] the error dialog and Try again (S0203)', () => {
  const host = Symbol('test host')
  afterEach(() => {
    releaseErrorHost(host)
    closeErrorDialog()
  })

  it('a modal-class error opens the dialog, and no toast', async () => {
    claimErrorHost(host)
    const sink = wired()
    sink.present(new Error('a bug'))
    await nextTick()
    expect(openDialogError.value?.facts.code).toBe('CLIENT_UNEXPECTED')
    expect(shown()).toEqual([])
  })

  it('the same code again counts in the open dialog; another modal-class error waits as a sticky toast', async () => {
    claimErrorHost(host)
    const sink = wired()
    sink.present(new Error('one'))
    await nextTick()
    sink.present(new Error('two'))
    await nextTick()
    expect(openDialogError.value?.count).toBe(2)
    sink.present(clientError('CLIENT_DECODE'))
    await nextTick()
    expect(openDialogError.value?.facts.code).toBe('CLIENT_UNEXPECTED')
    expect(shown()).toEqual([
      {
        tone: 'error',
        title: 'Finzytrack received an answer it could not read.',
        body: 'Quit Finzytrack and open it again. If it happens again, report a problem.',
        count: 1,
        sticky: true,
      },
    ])
  })

  it("a conflict's dialog gets Reload; another class gets none", async () => {
    claimErrorHost(host)
    const sink = createErrorSink()
    const scope = effectScope()
    scopes.push(scope)
    let reloads = 0
    scope.run(() => {
      showErrors(sink, { reload: () => (reloads += 1) })
    })
    sink.present(clientError('CLIENT_WRONG_WORKSPACE')) // class conflict
    await nextTick()
    // S0203 round 2 (Q2): the words fit the dialog's Reload (it reads the page again)
    expect(openDialogError.value?.facts.nextStep).toBe(
      'Reload the page. If it happens again, quit Finzytrack and open it again.',
    )
    openDialogError.value?.reload?.()
    expect(reloads).toBe(1)
    closeErrorDialog()
    sink.present(new Error('internal'))
    await nextTick()
    expect(openDialogError.value?.reload).toBeNull()
  })

  it('a retryable error with a Retry gets Try again, which reads again and closes the toast', async () => {
    const sink = wired()
    let reads = 0
    sink.present(clientError('CLIENT_NETWORK'), { retry: () => (reads += 1) })
    await nextTick()
    const [toast] = toastEntries.value
    expect(toast?.action?.label).toBe('Try again')
    toast?.action?.run()
    expect(reads).toBe(1)
  })

  it('S0280 fix round 3 (X1, the verifier’s repro): must not pass: a retryable error with Try again shown once per failure; it counts ×N', async () => {
    const sink = wired()
    for (const q of ['accounts', 'transactions', 'version']) {
      sink.present(clientError('CLIENT_NETWORK'), { retry: () => q })
      await nextTick()
    }
    expect(shown().map((t) => [t.title, t.count])).toEqual([[shown()[0]?.title, 3]])
    expect(toastEntries.value[0]?.action?.label).toBe('Try again')
  })

  it('a non-retryable error gets no Try again, even with a Retry', async () => {
    const sink = wired()
    sink.present(clientError('CLIENT_DECODE'), { retry: () => undefined })
    await nextTick()
    expect(toastEntries.value[0]?.action).toBeUndefined()
  })
})
