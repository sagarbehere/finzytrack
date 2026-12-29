// [BL-0352] [INV-16] [INV-33] [CAP-NOTIFY-ERRORS] The error dialog and Copy diagnostics (ARCHITECTURE.md §6.4, §6.6,
// §6.7: "a conflict modal with reload", "an INTERNAL modal with working Copy diagnostics"; S0203, the owner's picks E8a
// and E9a, 2026-12-01). One alert dialog: the server's words, focus on Close (the safe button), a folded Details that
// holds the code, the status and the correlation id (exactly what Copy copies), Reload for a conflict only, Esc closes
// and gives focus back, no timer. Copy: "Diagnostics copied" on success; a refused copy shows the text selected with
// the copy key and claims nothing. Must not pass: focus on Copy or Reload at open; a success toast after a refusal.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, shallowRef, type App, type VNodeChild } from 'vue'

import { provideClipboard, type CopyText } from '../../../src/components/app/clipboard'
import { provideDiagnostics, type DiagnosticsPort } from '../../../src/components/app/diagnostics'
import type { ErrorFacts } from '../../../src/components/app/errorFacts'
import ErrorHost from '../../../src/components/app/ErrorHost.vue'
import ErrorState from '../../../src/components/app/ErrorState.vue'
import QueryState from '../../../src/components/app/QueryState.vue'
import { provideTimeZone } from '../../../src/components/app/timeZone'
import { useQueryState } from '../../../src/components/app/useQueryState'
import { closeErrorDialog, showErrorDialog } from '../../../src/components/app/useErrorDialog'
import { dismissAllToasts, toastEntries } from '../../../src/components/app/useToasts'

const INTERNAL: ErrorFacts = {
  code: 'INTERNAL',
  errorClass: 'internal',
  message: 'Something went wrong inside Finzytrack.',
  nextStep: 'Copy the diagnostics and report a problem.',
  dataSafe: false,
  retryable: false,
  correlationId: '7f3c9a1e',
  status: 500,
}
const CONFLICT: ErrorFacts = {
  ...INTERNAL,
  code: 'LEDGER_EXTERNALLY_CHANGED',
  errorClass: 'conflict',
  message: 'Your ledger changed outside Finzytrack.',
  nextStep: 'Reload, then try again.',
  dataSafe: true,
}

const mounted: VueWrapper[] = []
afterEach(() => {
  closeErrorDialog()
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  dismissAllToasts()
  vi.useRealTimers()
})

function port(allow: boolean): DiagnosticsPort & { copied: string[]; copy: CopyText } {
  const copied: string[] = []
  return {
    copied,
    text: (e, at) =>
      `Error: ${e.code} · HTTP ${String(e.status)}\nCorrelation id: ${e.correlationId ?? ''}\nat ${String(at)}`,
    copy: (t) => {
      if (allow) copied.push(t)
      return Promise.resolve(allow)
    },
    copyKey: '⌘C',
  }
}

const component = (setup: () => () => VNodeChild) => defineComponent({ setup })
function mountHost(p: DiagnosticsPort & { copy: CopyText }, extra: () => VNodeChild = () => null): void {
  const wrapper = mount(
    component(() => {
      provideDiagnostics(p)
      provideClipboard(p.copy)
      return () => h('div', [h('button', { id: 'opener' }, 'Open'), extra(), h(ErrorHost)])
    }),
    {
      attachTo: document.body,
      // the app's time zone port (BL-1048): the stale strip writes the time it was read in it
      global: {
        plugins: [
          {
            install: (app: App) => {
              provideTimeZone(app, () => 'UTC')
            },
          },
        ],
      },
    },
  )
  mounted.push(wrapper)
}

const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
const button = (label: string) =>
  [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim() === label)

describe('[BL-0352] the error dialog', () => {
  it('opens one alert dialog in the error words with focus on Close, and nothing closes it by a timer', async () => {
    vi.useFakeTimers()
    mountHost(port(true))
    document.getElementById('opener')?.focus()
    expect(showErrorDialog(INTERNAL, { at: 5 })).toBe(true)
    await flushPromises()
    await nextTick()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    expect(dialog()?.textContent).toContain('Something went wrong inside Finzytrack.')
    expect(dialog()?.textContent).toContain('Copy the diagnostics and report a problem.')
    expect(dialog()?.textContent).not.toContain('safe')
    expect(document.activeElement).toBe(button('Close'))
    expect(button('Reload')).toBeUndefined()
    await vi.advanceTimersByTimeAsync(600_000)
    expect(dialog()).not.toBeNull()
  })

  it('Details is folded, and holds the code, the status and the correlation id: the text Copy copies', async () => {
    const p = port(true)
    mountHost(p)
    showErrorDialog(INTERNAL, { at: 5 })
    await flushPromises()
    const details = button('Details')
    expect(details?.getAttribute('aria-expanded')).toBe('false')
    details?.click()
    await nextTick()
    expect(details?.getAttribute('aria-expanded')).toBe('true')
    const pre = document.querySelector('pre')
    expect(pre?.textContent).toBe('Error: INTERNAL · HTTP 500\nCorrelation id: 7f3c9a1e\nat 5')
    const copy = button('Copy diagnostics')
    copy?.focus()
    copy?.click()
    await flushPromises()
    expect(p.copied).toEqual([pre?.textContent])
    expect(toastEntries.value.map((t) => [t.tone, t.title])).toEqual([['info', 'Diagnostics copied']])
    expect(document.activeElement).toBe(copy) // the toast never takes focus
  })

  it('a refused copy shows the text selected with the copy key, and claims nothing', async () => {
    mountHost(port(false))
    showErrorDialog(INTERNAL, { at: 5 })
    await flushPromises()
    button('Copy diagnostics')?.click()
    await flushPromises()
    await nextTick()
    const area = document.querySelector('textarea')
    expect(area?.value).toBe('Error: INTERNAL · HTTP 500\nCorrelation id: 7f3c9a1e\nat 5')
    expect(document.activeElement).toBe(area)
    expect(area?.selectionEnd).toBe(area?.value.length)
    expect(dialog()?.textContent).toContain('Press ⌘C to copy it.')
    expect(toastEntries.value).toEqual([])
  })

  it('a conflict offers Reload, which reads again and closes; its safe sentence shows', async () => {
    mountHost(port(true))
    let reloads = 0
    showErrorDialog(CONFLICT, { reload: () => (reloads += 1) })
    await flushPromises()
    expect(dialog()?.textContent).toContain('Your ledger files are safe. Reload, then try again.')
    expect(document.activeElement).toBe(button('Close'))
    const order = [...(dialog()?.querySelectorAll('button') ?? [])].map((b) => b.textContent.trim())
    expect(order).toEqual(['Details', 'Copy diagnostics', 'Reload', 'Close'])
    button('Reload')?.click()
    await flushPromises()
    expect(reloads).toBe(1)
    expect(dialog()).toBeNull()
  })

  it('the same code again shows ×2 in the open dialog; another code is refused (the caller toasts it)', async () => {
    mountHost(port(true))
    showErrorDialog(INTERNAL)
    expect(showErrorDialog(INTERNAL)).toBe(true)
    await flushPromises()
    expect(dialog()?.textContent).toContain('×2')
    expect(showErrorDialog(CONFLICT)).toBe(false)
  })

  it('with no host, nothing is shown and the caller is told (false)', () => {
    expect(showErrorDialog(INTERNAL)).toBe(false)
  })

  it('Esc closes it and gives focus back to where it was', async () => {
    mountHost(port(true))
    const opener = document.getElementById('opener')
    opener?.focus()
    showErrorDialog(INTERNAL)
    await flushPromises()
    dialog()?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    await nextTick()
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(opener)
  })
})

describe('[L9-14] [BL-0092] ErrorState', () => {
  it('offers Try again only for a retryable error, never takes focus, and copies through the port', async () => {
    const p = port(true)
    const retries: number[] = []
    mountHost(p, () => [
      h(ErrorState, { error: INTERNAL, at: 1, onRetry: () => retries.push(1) }),
      h(ErrorState, { error: { ...CONFLICT, retryable: true }, at: 2, onRetry: () => retries.push(2) }),
    ])
    const tryAgain = [...document.querySelectorAll('button')].filter((b) => b.textContent.trim() === 'Try again')
    expect(tryAgain).toHaveLength(1)
    tryAgain[0]?.click()
    expect(retries).toEqual([2])
    expect(document.querySelectorAll('[role="alert"]')).toHaveLength(2)
    expect(document.activeElement).toBe(document.body)
    button('Copy diagnostics')?.click()
    await flushPromises()
    expect(p.copied).toHaveLength(1)
  })

  it('a refused copy shows the text, selected, with the copy key', async () => {
    mountHost(port(false), () => h(ErrorState, { error: INTERNAL, at: 1 }))
    button('Copy diagnostics')?.click()
    await flushPromises()
    await nextTick()
    expect(document.querySelector('textarea')?.value).toContain('Error: INTERNAL')
    expect(document.body.textContent).toContain('Press ⌘C to copy it.')
    expect(toastEntries.value).toEqual([])
  })
})

describe('[L9-14] the stale strip without Try again: Copy diagnostics (S0203 round 2, V2-4)', () => {
  /** A page whose data is on screen and whose re-read failed with an error Try again cannot mend. */
  const StalePage = component(() => {
    const q = {
      data: shallowRef<readonly string[] | undefined>(['Assets:Bank']),
      error: shallowRef<unknown>(INTERNAL),
      isFetching: shallowRef(false),
      dataUpdatedAt: shallowRef(1_796_135_520_000),
      errorUpdatedAt: shallowRef(7),
      refetch: () => Promise.resolve(),
    }
    const state = useQueryState<readonly string[]>(q)
    return () =>
      h(
        QueryState<readonly string[]>,
        { state, noun: 'accounts', columns: 1 },
        {
          head: () => h('tr', [h('th', 'Account')]),
          empty: () => null,
          default: () => h('tr', [h('td', 'Assets:Bank')]),
        },
      )
  })

  it('offers Copy diagnostics, not Try again, and copies the summary with "Diagnostics copied"', async () => {
    const p = port(true)
    mountHost(p, () => h(StalePage))
    expect(button('Try again')).toBeUndefined()
    button('Copy diagnostics')?.click()
    await flushPromises()
    expect(p.copied).toEqual(['Error: INTERNAL · HTTP 500\nCorrelation id: 7f3c9a1e\nat 7'])
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Diagnostics copied'])
  })

  it('a refused copy shows the text selected with the copy key, and claims nothing', async () => {
    mountHost(port(false), () => h(StalePage))
    button('Copy diagnostics')?.click()
    await flushPromises()
    await nextTick()
    const area = document.querySelector('textarea')
    expect(area?.value).toBe('Error: INTERNAL · HTTP 500\nCorrelation id: 7f3c9a1e\nat 7')
    expect(document.activeElement).toBe(area)
    expect(document.body.textContent).toContain('Press ⌘C to copy it.')
    expect(toastEntries.value).toEqual([])
  })

  it('before any press and after a copy that worked: no selected text, no "could not copy" (S0203 round 3, V3-1)', async () => {
    mountHost(port(true), () => h(StalePage))
    await flushPromises()
    expect(document.querySelector('textarea')).toBeNull()
    expect(document.body.textContent).not.toContain('could not copy')
    button('Copy diagnostics')?.click()
    await flushPromises()
    expect(document.querySelector('textarea')).toBeNull()
    expect(document.body.textContent).not.toContain('could not copy')
  })
})
