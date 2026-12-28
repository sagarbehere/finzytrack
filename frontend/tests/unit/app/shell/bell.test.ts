// [CAP-NOTIFY-PANEL] [CAP-NOTIFY-TOASTS] [INV-28] The bell's sources in the shell (S0207, BL-0331; the owner's pick
// P4a, 2026-12-02): every toast is an entry (a press on the toast marks it read), every error the error dialog shows
// is an entry recorded read (it was seen), band notices are not entries; a change of the open workspace clears the
// bell, as it closes the toasts; entries older than an hour are pruned every minute, by the app's clock (IMP-0101).
import type { QueryClient } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { clientError, decodeError } from '../../../../src/api/errors'
import { useErrors } from '../../../../src/app/errors'
import { useNotices } from '../../../../src/app/notices'
import { dismissAllToasts, showToast } from '../../../../src/components/app/useToasts'
import { closeErrorDialog } from '../../../../src/components/app/useErrorDialog'
import { switchAnswers as S } from '../../fixtures/switch'
import { fakeServer, mountShell, routes, settle, unmountAll } from '../switch/shell'

afterEach(() => {
  unmountAll()
  dismissAllToasts()
  closeErrorDialog()
  vi.useRealTimers()
})

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const wrapper = await mountShell(fakeServer(routes(over)))
  const notices = wrapper.vm.$.appContext.app.runWithContext(() => useNotices())
  return { wrapper, notices }
}

describe("[CAP-NOTIFY-PANEL] the bell lists the toasts and the dialog's errors", () => {
  it('a toast is an entry; a press on the toast marks it read', async () => {
    const { notices } = await shell()
    showToast({ tone: 'error', title: 'Could not read the accounts.', body: 'Try again.' })
    await settle()
    expect(notices.items.value.map((n) => [n.title, n.tone, n.read])).toEqual([
      ['Could not read the accounts.', 'error', false],
    ])
    document.querySelector<HTMLElement>('[data-sonner-toast] p')?.click() // a click in the toast
    expect(notices.unread.value).toBe(0)
  })

  it("an error toast's entry carries its code and reference", async () => {
    const { wrapper, notices } = await shell()
    const errors = wrapper.vm.$.appContext.app.runWithContext(() => useErrors())
    errors.present(
      decodeError(503, {
        error: {
          code: 'ENGINE_QUEUE_FULL',
          class: 'unavailable',
          message: 'Finzytrack is busy with other ledger work.',
          data_safe: true,
          next_step: 'Please try again in a moment.',
          issues: [],
          retryable: true,
          retry_after_ms: null,
          details: null,
          correlation_id: 'ref-77',
          outcome: 'not_saved', // S1052: the server's outcome for the code
        },
      }),
    )
    await settle()
    const entry = notices.items.value.find((n) => n.title === 'Finzytrack is busy with other ledger work.')
    expect(entry?.facts).toEqual({ code: 'ENGINE_QUEUE_FULL', reference: 'ref-77' })
    expect(entry?.body).toBe('Please try again in a moment.')
  })

  it('an error the dialog shows is an entry, recorded read', async () => {
    const { wrapper, notices } = await shell()
    const errors = wrapper.vm.$.appContext.app.runWithContext(() => useErrors())
    errors.present(clientError('CLIENT_UNEXPECTED'))
    await settle()
    expect(document.querySelector('[role="alertdialog"], [role="dialog"]')?.textContent).toContain(
      'Something went wrong in Finzytrack.',
    )
    expect(notices.items.value.map((n) => [n.title, n.read, n.facts?.code])).toEqual([
      ['Something went wrong in Finzytrack.', true, 'CLIENT_UNEXPECTED'],
    ])
  })

  it('band notices are not entries @regression-guard', async () => {
    const { notices } = await shell()
    notices.show({ id: 'x', tone: 'warning', rank: 'data', title: 'A band notice.', body: '' })
    await settle()
    expect(notices.items.value).toEqual([])
  })
})

describe('[CAP-NOTIFY-PANEL] [INV-28] the bell ends with its workspace', () => {
  // must-not-pass: an entry about Personal still listed once Business is open
  it('a switch that opens another workspace clears the bell', async () => {
    const { wrapper, notices } = await shell({ 'GET /api/switch': [S.IDLE, S.OPENED] })
    showToast({ tone: 'error', title: 'About Personal' })
    await settle()
    expect(notices.items.value).toHaveLength(1)
    // the switch is read again (as its poll would): Business is open now
    const client = wrapper.vm.$.appContext.provides['VUE_QUERY_CLIENT'] as QueryClient
    await client.invalidateQueries()
    await settle()
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).toContain('Business')
    expect(notices.items.value).toEqual([])
  })
})

describe('[CAP-NOTIFY-PANEL] pruning', () => {
  it('drops entries older than an hour, checked every minute', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    const { notices } = await shell()
    showToast({ tone: 'error', title: 'Old' })
    await flushPromises()
    vi.advanceTimersByTime(60 * 60_000)
    expect(notices.items.value).toHaveLength(1) // exactly an hour old: kept
    vi.advanceTimersByTime(60_000)
    expect(notices.items.value).toEqual([])
  })
})

describe('[CAP-NOTIFY-PANEL] the shell gone (S0207 verifier F4)', () => {
  // mutant M14: the recorder left set after the shell unmounted
  it('a toast after the shell is gone is no entry of its bell', async () => {
    const { notices } = await shell()
    unmountAll()
    showToast({ tone: 'info', title: 'After the shell' })
    expect(notices.items.value).toEqual([])
  })

  // mutant M13: the pruning interval left running
  it('stops pruning when the shell is gone', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    const { notices } = await shell()
    showToast({ tone: 'error', title: 'Old' })
    await flushPromises()
    unmountAll()
    vi.advanceTimersByTime(2 * 60 * 60_000)
    expect(notices.items.value).toHaveLength(1)
  })
})
