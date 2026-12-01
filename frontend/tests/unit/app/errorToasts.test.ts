// [L9-13] [L8.M-15] [L2-05] The error path shows its errors as toasts (ARCHITECTURE.md §6.4; S0198; the owner,
// 2026-12-01: until the error modal row lands, modal-class errors show as error toasts that stay, in the error's own
// words). Every error the sink records is shown once, in its own words (what happened, then the next step), and stays
// until dismissed (D4b: errors stay). The same error again is the same toast with its count. Errors a screen shows
// itself (a query with `meta.errors: 'state'`, the boot's) never reach the sink.
import { afterEach, describe, expect, it } from 'vitest'
import { effectScope, nextTick } from 'vue'

import { clientError } from '../../../src/api/errors'
import { createErrorSink, NOTICE_HISTORY } from '../../../src/app/errors'
import { showErrorToasts } from '../../../src/app/errors/toasts'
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
    showErrorToasts(sink)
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

  it('a modal-class error (internal) shows as an error toast that stays, until the error modal exists', async () => {
    const sink = wired()
    sink.present(new Error('a bug')) // not an AppError: CLIENT_UNEXPECTED, class internal
    await nextTick()
    expect(shown()).toEqual([
      {
        tone: 'error',
        title: 'Something went wrong in Finzytrack.',
        body: 'Reload the window. If it happens again, report a problem.',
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
      showErrorToasts(sink)
    })
    await nextTick()
    expect(shown()).toEqual([])
    sink.present(clientError('CLIENT_DECODE')) // news: only it shows
    await nextTick()
    expect(shown().map((t) => t.title)).toEqual(['Finzytrack received an answer it could not read.'])
  })
})
