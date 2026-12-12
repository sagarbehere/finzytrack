// [L8.M-15] [L9-13] [INV-10] [INV-33] Toasts (ADR-0035; S0198; the owner's picks of 2026-12-01 on the toasts canvas,
// "All as recommended"): one store (`useToasts`), one `ToastHost` over vue-sonner. A repeat shows again (a fresh toast
// with its count, its timer started again); at most five at once; info and success close after TOAST_DURATION_MS,
// errors, warnings and toasts with an action stay; every toast sits in the live region; the key ⌥T / Alt+T reaches the
// newest toast and Esc gives focus back.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, effectScope, h, nextTick, ref } from 'vue'
import { toast as sonner } from 'vue-sonner'

import ToastHost from '../../../src/components/app/ToastHost.vue'
import { useModalPresence } from '../../../src/components/app/modalPresence'
import {
  dismissAllToasts,
  dismissToast,
  focusToasts,
  MAX_TOASTS,
  pauseToast,
  setToastRecorder,
  showToast,
  TOAST_DURATION_MS,
  toastEntries,
} from '../../../src/components/app/useToasts'

const titles = () => toastEntries.value.map((t) => t.title)

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  // the hand-over to vue-sonner runs one per task: let a fake clock run it out, so no hand-over is left waiting
  if (vi.isFakeTimers()) vi.runOnlyPendingTimers()
  vi.useRealTimers()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

describe('[L8.M-15] [CAP-NOTIFY-TOASTS] how long a toast stays (D4b)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  it('the timed duration is 5 s, in one constant', () => {
    expect(TOAST_DURATION_MS).toBe(5000)
  })

  it('closes an info or a success toast after TOAST_DURATION_MS, not before', () => {
    showToast({ tone: 'info', title: 'Diagnostics copied' })
    showToast({ tone: 'success', title: 'Prices updated' })
    vi.advanceTimersByTime(TOAST_DURATION_MS - 1)
    expect(titles()).toEqual(['Prices updated', 'Diagnostics copied'])
    vi.advanceTimersByTime(1)
    expect(titles()).toEqual([])
  })

  it('keeps errors, warnings, sticky toasts and toasts with an action until dismissed', () => {
    showToast({ tone: 'error', title: 'Could not load the accounts' })
    showToast({ tone: 'warning', title: 'Prices are old' })
    showToast({ tone: 'info', title: 'Sticky', sticky: true })
    showToast({ tone: 'success', title: 'With action', action: { label: 'Undo', run: () => undefined } })
    vi.advanceTimersByTime(TOAST_DURATION_MS * 20)
    expect(titles()).toHaveLength(4)
  })

  it('S0280: a success toast with an action that says `timed` closes after TOAST_DURATION_MS, not before (owner, 2026-12-09: "Close after 5 s"); paused like any timed toast', () => {
    const id = showToast({
      tone: 'success',
      title: 'Saved 1 transaction.',
      action: { label: 'Undo', run: () => undefined },
      timed: true,
    })
    vi.advanceTimersByTime(1000)
    pauseToast(id, 'focus', true)
    vi.advanceTimersByTime(TOAST_DURATION_MS * 10)
    expect(titles()).toEqual(['Saved 1 transaction.'])
    pauseToast(id, 'focus', false)
    vi.advanceTimersByTime(TOAST_DURATION_MS - 1)
    expect(titles()).toEqual(['Saved 1 transaction.'])
    vi.advanceTimersByTime(1)
    expect(titles()).toEqual([])
  })

  it('S0280 fix round 2 (V3), narrowed in round 3 (X1): must not pass: two toasts whose action is about different things merge, so one press runs only the newer action', () => {
    const undone: string[] = []
    // as the saved toast does: its key names the change its Undo undoes
    const undo = (id: string) => ({ key: `undo:${id}`, action: { label: 'Undo', run: () => undone.push(id) } })
    showToast({ tone: 'success', title: 'Saved 1 transaction.', timed: true, ...undo('A') })
    showToast({ tone: 'success', title: 'Saved 1 transaction.', timed: true, ...undo('B') })
    expect(toastEntries.value).toHaveLength(2)
    expect(toastEntries.value.map((t) => t.count)).toEqual([1, 1])
    for (const t of toastEntries.value) t.action?.run()
    expect(undone.sort()).toEqual(['A', 'B'])
  })

  it('S0280: must not pass: `timed` makes an error or a warning close', () => {
    showToast({ tone: 'error', title: 'E', action: { label: 'Retry', run: () => undefined }, timed: true })
    showToast({ tone: 'warning', title: 'W', timed: true })
    vi.advanceTimersByTime(TOAST_DURATION_MS * 20)
    expect(titles()).toHaveLength(2)
  })

  it('a pause (pointer or focus) stops the clock; when the last pause ends the toast has its whole time again', () => {
    const id = showToast({ tone: 'info', title: 'Paused' })
    vi.advanceTimersByTime(1000)
    pauseToast(id, 'pointer', true)
    vi.advanceTimersByTime(TOAST_DURATION_MS * 10)
    pauseToast(id, 'focus', true)
    pauseToast(id, 'pointer', false)
    vi.advanceTimersByTime(TOAST_DURATION_MS * 10)
    expect(titles()).toEqual(['Paused']) // still paused by focus
    pauseToast(id, 'focus', false)
    vi.advanceTimersByTime(TOAST_DURATION_MS - 1)
    expect(titles()).toEqual(['Paused'])
    vi.advanceTimersByTime(1)
    expect(titles()).toEqual([])
  })

  it('waits while a modal dialog is open, and goes on when it closes', () => {
    const open = ref(false)
    const scope = effectScope()
    scope.run(() => {
      useModalPresence(open)
    })
    showToast({ tone: 'success', title: 'Saved elsewhere' })
    vi.advanceTimersByTime(1000)
    open.value = true
    return nextTick().then(() => {
      vi.advanceTimersByTime(TOAST_DURATION_MS * 10)
      expect(titles()).toEqual(['Saved elsewhere'])
      open.value = false
      return nextTick().then(() => {
        vi.advanceTimersByTime(TOAST_DURATION_MS - 1)
        expect(titles()).toEqual(['Saved elsewhere'])
        vi.advanceTimersByTime(1)
        expect(titles()).toEqual([])
        scope.stop()
      })
    })
  })

  it('a toast shown while a dialog is open waits too, and a pause that ends under the dialog keeps it waiting', async () => {
    const open = ref(true)
    const scope = effectScope()
    scope.run(() => {
      useModalPresence(open)
    })
    await nextTick()
    const id = showToast({ tone: 'info', title: 'Raised under a dialog' })
    pauseToast(id, 'pointer', true)
    pauseToast(id, 'pointer', false)
    vi.advanceTimersByTime(TOAST_DURATION_MS * 10)
    expect(titles()).toEqual(['Raised under a dialog'])
    open.value = false
    await nextTick()
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(titles()).toEqual([])
    scope.stop()
  })

  it('a dialog that unmounts while open stops holding the timers', async () => {
    const scope = effectScope()
    scope.run(() => {
      useModalPresence(ref(true))
    })
    showToast({ tone: 'info', title: 'Held' })
    await nextTick()
    vi.advanceTimersByTime(TOAST_DURATION_MS * 3)
    expect(titles()).toEqual(['Held'])
    scope.stop()
    await nextTick()
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(titles()).toEqual([])
  })

  it('one edit of TOAST_DURATION_MS changes every timed toast: no other duration is written in the toast code', () => {
    const files = [
      'src/components/app/useToasts.ts',
      'src/components/app/ToastHost.vue',
      'src/components/app/ToastCard.vue',
      'src/app/errors/present.ts',
    ]
    for (const f of files) {
      const text = readFileSync(resolve(__dirname, '../../..', f), 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/<!--[\s\S]*?-->/g, '')
        .replace(/\/\/.*$/gm, '') // comments may name dates and slice numbers
      const numbers = [...text.matchAll(/(?<![\w.#-])\d[\d_]{2,}(?![\w%])/g)].map((m) => m[0])
      const allowed = f.endsWith('useToasts.ts') ? ['5000'] : []
      expect(numbers, f).toEqual(allowed)
    }
    // vue-sonner's own timer is never used: every toast handed to it lasts forever, and ours closes it. A host is
    // mounted: with none, nothing is handed over (S0302 fix round 1, F1).
    mountHost()
    const custom = vi.spyOn(sonner, 'custom')
    showToast({ tone: 'info', title: 'A' })
    showToast({ tone: 'error', title: 'B' })
    vi.advanceTimersByTime(1) // handed over one per task
    expect(custom.mock.calls.map((c) => c[1]?.duration)).toEqual([Infinity, Infinity])
  })
})

describe('[L8.M-15] a repeated toast shows again (D7a)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  it('a repeat while shown is one fresh toast with its count, and its timer starts again', () => {
    showToast({ tone: 'info', title: 'Diagnostics copied' })
    vi.advanceTimersByTime(4000)
    const first = toastEntries.value[0]
    showToast({ tone: 'info', title: 'Diagnostics copied' })
    expect(toastEntries.value).toHaveLength(1)
    expect(toastEntries.value[0]?.count).toBe(2)
    expect(toastEntries.value[0]?.id).not.toBe(first?.id) // a new toast: read aloud again (the v0.3 bug: swallowed)
    vi.advanceTimersByTime(4000) // 8 s after the first: the old timer would have closed it
    expect(titles()).toEqual(['Diagnostics copied'])
    vi.advanceTimersByTime(TOAST_DURATION_MS - 4000)
    expect(titles()).toEqual([])
  })

  it('a repeat after the toast closed shows again, counted from one', () => {
    showToast({ tone: 'success', title: 'Prices updated' })
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(titles()).toEqual([])
    showToast({ tone: 'success', title: 'Prices updated' })
    expect(toastEntries.value.map((t) => [t.title, t.count])).toEqual([['Prices updated', 1]])
  })

  it('the same words in another tone, body or key are another toast', () => {
    showToast({ tone: 'error', title: 'Failed', body: 'One' })
    showToast({ tone: 'error', title: 'Failed', body: 'Two' })
    showToast({ tone: 'warning', title: 'Failed', body: 'One' })
    showToast({ tone: 'error', title: 'Failed', body: 'One', key: 'ENGINE_UNAVAILABLE' })
    expect(toastEntries.value.map((t) => t.count)).toEqual([1, 1, 1, 1])
    showToast({ tone: 'error', title: 'Failed', body: 'One', key: 'ENGINE_UNAVAILABLE' })
    expect(toastEntries.value.map((t) => t.count)).toEqual([2, 1, 1, 1])
  })

  it('a repeat moves to the front of the stack', () => {
    showToast({ tone: 'error', title: 'A' })
    showToast({ tone: 'error', title: 'B' })
    showToast({ tone: 'error', title: 'A' })
    expect(titles()).toEqual(['A', 'B'])
  })
})

describe('[L8.M-15] [INV-10] many toasts (D2a)', () => {
  it(`keeps at most ${String(MAX_TOASTS)}: the next one closes the oldest`, () => {
    expect(MAX_TOASTS).toBe(5)
    for (const t of ['1', '2', '3', '4', '5', '6', '7']) showToast({ tone: 'error', title: t })
    expect(titles()).toEqual(['7', '6', '5', '4', '3'])
  })

  it('"Dismiss all" closes every toast', () => {
    for (const t of ['1', '2', '3']) showToast({ tone: 'error', title: t })
    dismissAllToasts()
    expect(titles()).toEqual([])
  })

  it("vue-sonner's history stays bounded however many toasts were shown", () => {
    const before = sonner.getHistory().length
    for (let i = 0; i < 300; i += 1) showToast({ tone: 'error', title: `T${String(i)}` })
    // with no host drawing them, an id is free as soon as its toast leaves the store
    expect(sonner.getHistory().length - before).toBeLessThanOrEqual(MAX_TOASTS + 1)
    expect(titles()).toHaveLength(MAX_TOASTS)
  })
})

// ---- the host, in the DOM ----

const component = (render: () => ReturnType<typeof h>) => defineComponent({ setup: () => render })
function mountHost(): VueWrapper {
  const w = mount(
    component(() => h('div', [h('button', { id: 'before' }, 'Before'), h(ToastHost, { apple: true })])),
    { attachTo: document.body },
  )
  mounted.push(w)
  return w
}
const region = () => document.querySelector<HTMLElement>('section[aria-live="polite"]')
// A closed toast stays in the DOM while vue-sonner's closing animation runs (data-removed): only the shown ones count.
const cards = () => [...document.querySelectorAll<HTMLElement>('[data-sonner-toast]:not([data-removed="true"])')]
const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await nextTick()
    await new Promise((r) => setTimeout(r, 0)) // toasts are handed to vue-sonner one per task
  }
  await flushPromises()
}

describe('[L9-13] [L8.M-15] the toast host', () => {
  it('draws every toast inside the live region, with its title and body', async () => {
    mountHost()
    showToast({ tone: 'success', title: 'Prices updated', body: '12 prices for 30 Nov 2026.' })
    await settle()
    expect(region()?.textContent).toContain('Prices updated')
    expect(region()?.textContent).toContain('12 prices for 30 Nov 2026.')
  })

  it('shows the count as a "×N" pill, read as "N times"', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Could not load the accounts' })
    showToast({ tone: 'error', title: 'Could not load the accounts' })
    showToast({ tone: 'error', title: 'Could not load the accounts' })
    await settle()
    expect(cards()).toHaveLength(1)
    const pill = cards()[0]?.querySelector('p span[aria-hidden="true"]')
    expect(pill?.textContent.trim()).toBe('×3')
    expect(cards()[0]?.querySelector('.sr-only')?.textContent.trim()).toBe('3 times')
  })

  it('an error is announced as an alert; other tones are not', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Broke' })
    showToast({ tone: 'info', title: 'Fine' })
    await settle()
    const byTitle = (t: string) => cards().find((c) => c.textContent.includes(t))
    expect(byTitle('Broke')?.querySelector('[role="alert"]')).not.toBeNull()
    expect(byTitle('Fine')?.querySelector('[role="alert"]')).toBeNull()
  })

  it('an action runs once and closes its toast; the second click of a double click is not a press', async () => {
    mountHost()
    const run = vi.fn()
    showToast({ tone: 'error', title: 'Failed', action: { label: 'Try again', run } })
    await settle()
    const button = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Try again')
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    expect(run).not.toHaveBeenCalled()
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    expect(run).toHaveBeenCalledTimes(1)
    expect(titles()).toEqual([])
  })

  it('a toast closes with its Dismiss button', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Failed' })
    await settle()
    const dismiss = cards()[0]?.querySelector<HTMLButtonElement>('button[aria-label="Dismiss"]')
    dismiss?.click()
    expect(titles()).toEqual([])
  })

  it('offers "Dismiss all (N)" from two toasts on, which closes them all', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'A' })
    await settle()
    const all = () => [...document.querySelectorAll('button')].find((b) => b.textContent.startsWith('Dismiss all'))
    expect(all()).toBeUndefined()
    showToast({ tone: 'error', title: 'B' })
    await settle()
    expect(all()?.textContent.trim()).toBe('Dismiss all (2)')
    all()?.click()
    expect(titles()).toEqual([])
  })

  it('draws the toasts shown before it was mounted (a toaster sees only what is published after it)', async () => {
    showToast({ tone: 'error', title: 'Early' })
    mountHost()
    await settle()
    expect(cards().map((c) => c.textContent)).toEqual([expect.stringContaining('Early')])
  })

  it('a second host draws nothing (one host, as ConfirmHost)', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    mountHost()
    mountHost()
    showToast({ tone: 'error', title: 'Once' })
    await settle()
    expect(document.querySelectorAll('section[aria-live="polite"]')).toHaveLength(1)
    expect(cards()).toHaveLength(1)
  })
})

describe('[L9-13] the stack (D2a)', () => {
  it('toasts raised together stack newest in front, in order, when the stack opens', async () => {
    mountHost()
    for (const t of ['1', '2', '3', '4', '5']) showToast({ tone: 'error', title: `Toast ${t}` })
    await settle()
    // vue-sonner orders the open stack by the heights its items report; items that mount in one render scramble it
    const order = cards()
      .map((c) => ({ title: c.textContent.trim().slice(0, 7), index: Number(c.dataset['index']) }))
      .sort((a, b) => a.index - b.index)
      .map((c) => c.title)
    expect(order).toEqual(['Toast 5', 'Toast 4', 'Toast 3', 'Toast 2', 'Toast 1'])
    const offsets = cards()
      .sort((a, b) => Number(a.dataset['index']) - Number(b.dataset['index']))
      .map((c) => Number.parseFloat(c.style.getPropertyValue('--offset')))
    expect(offsets).toEqual([...offsets].sort((a, b) => a - b)) // each further back than the one in front of it
    expect(new Set(offsets).size).toBe(5)
  })
})

describe('[L9-13] the hand-over to vue-sonner', () => {
  it('[INV-10] an id is reused once its item has left the page: the same burst again makes no new ids', async () => {
    mountHost()
    const settleLong = async () => {
      for (let i = 0; i < 30; i += 1) {
        await flushPromises()
        await nextTick()
        await new Promise((r) => setTimeout(r, 20))
      }
    }
    const burst = async (tag: string) => {
      for (let i = 0; i < 10; i += 1) showToast({ tone: 'error', title: `${tag}${String(i)}` })
      await settleLong()
    }
    await burst('A')
    await burst('B') // the ids it needs while A's items are still leaving are made now
    const made = sonner.getHistory().length
    await burst('C')
    await burst('D')
    expect(sonner.getHistory().length).toBe(made) // B's and C's items left the page: their ids are reused
    expect(cards()).toHaveLength(MAX_TOASTS)
  })

  for (const n of [10, 64, 70, 200]) {
    it(`a burst of ${String(n)} distinct toasts draws exactly the ${String(MAX_TOASTS)} the store holds`, async () => {
      mountHost()
      for (let i = 0; i < n; i += 1) showToast({ tone: 'error', title: `E${String(i)}` })
      for (let i = 0; i < 30; i += 1) {
        await flushPromises()
        await nextTick()
        await new Promise((r) => setTimeout(r, 20)) // vue-sonner's removals: frames, then its closing animation
      }
      const drawn = cards()
        .map((c) => c.textContent.trim().split(/\s/)[0])
        .sort()
      expect(drawn).toEqual(toastEntries.value.map((t) => t.title).sort())
      expect(drawn).toHaveLength(MAX_TOASTS)
    })
  }

  // S0270 (the gallery's repeat flow failing in WebKit on CI, second sighting): vue-sonner's item, as it unmounts,
  // dismisses its id once more (`onBeforeUnmount` → `removeToast` → `ToastState.dismiss`), and that dismiss lands two
  // animation frames later; a toast that took the id in between was closed by it and never seen.
  // The frames: 0, in the same task as the removal; 1, in the frame vue-sonner's late dismiss is published in; 2, in
  // the frame the toaster marks the id deleted in: by then the id is free again, so the toast takes the leaving
  // item's id (INV-10's bound: no new id made); at 0 and 1 the id is still busy and a new one is made.
  it.each([
    [0, 'a new id'],
    [1, 'a new id'],
    [2, "the leaving item's id"],
  ])(
    "a toast shown %i frames after an item leaves the page stays (the leaving item's late dismiss closes nothing) and takes %s",
    async (frames, id) => {
      mountHost()
      showToast({ tone: 'error', title: 'First' })
      await settle()
      const shown: string[] = []
      let left: string | undefined
      const after = (n: number, run: () => void): void => {
        if (n === 0) run()
        else
          requestAnimationFrame(() => {
            after(n - 1, run)
          })
      }
      // runs after the host's own observer (created first), as the user's next toast could
      const watcher = new MutationObserver((records) => {
        for (const r of records)
          for (const node of r.removedNodes)
            if (node instanceof HTMLElement && node.dataset['testid'] !== undefined) {
              left = node.dataset['testid']
              after(frames, () => shown.push(showToast({ tone: 'error', title: 'Second' })))
            }
      })
      watcher.observe(document.body, { childList: true, subtree: true })
      dismissAllToasts()
      for (let i = 0; i < 30 && shown.length === 0; i += 1) {
        await flushPromises()
        await new Promise((r) => setTimeout(r, 20)) // vue-sonner's removal: frames, then its closing animation
      }
      watcher.disconnect()
      expect(shown).toHaveLength(1)
      for (let i = 0; i < 30; i += 1) {
        await flushPromises()
        await new Promise((r) => setTimeout(r, 20)) // any late dismiss: frames, then the closing animation
      }
      expect(toastEntries.value.map((t) => t.title)).toEqual(['Second'])
      expect(cards().map((c) => c.textContent)).toEqual([expect.stringContaining('Second')])
      expect(left).toBeDefined()
      expect(cards()[0]?.dataset['testid'] === left).toBe(id === "the leaving item's id")
    },
  )

  it('a toast closed before it was handed over is never drawn', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'First' })
    const second = showToast({ tone: 'error', title: 'Second' }) // waits for the next task
    const custom = vi.spyOn(sonner, 'custom')
    dismissToast(second)
    await settle()
    expect(custom).not.toHaveBeenCalled() // not handed over at all (it would flash, then leave)
    expect(cards().map((c) => c.textContent)).toEqual([expect.stringContaining('First')])
  })
})

describe('[L9-13] a second host', () => {
  it('takes over, toasts and key, when the first one unmounts', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const first = mountHost()
    mountHost()
    first.unmount()
    showToast({ tone: 'error', title: 'Taken over' }) // before the second host has drawn its toaster
    await settle()
    expect(cards()).toHaveLength(1)
    expect(focusToasts()).toBe(true)
  })
})

describe('[INV-33] [L9-13] the keyboard reaches the toasts (D5a)', () => {
  it('a timed toast reached with the key waits while focus is in the toasts, and goes on when focus leaves (D4b)', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const step = async () => {
      for (let i = 0; i < 8; i += 1) {
        await flushPromises()
        await nextTick()
        await vi.advanceTimersByTimeAsync(1)
      }
    }
    mountHost()
    showToast({ tone: 'info', title: 'Prices updated' })
    await step()
    const before = document.getElementById('before') as HTMLElement
    before.focus()
    expect(focusToasts()).toBe(true)
    await step()
    expect((document.activeElement as HTMLElement).matches('[data-sonner-toast]')).toBe(true)
    vi.advanceTimersByTime(TOAST_DURATION_MS * 3)
    expect(titles()).toEqual(['Prices updated'])
    before.focus() // focus leaves the toasts: the clock runs its whole time again
    await step()
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(titles()).toEqual([])
  })

  it('a focused toast that is removed releases the hold, even with no focusout (WebKit; verifier round 2, F1)', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Failed' })
    await settle()
    const item = cards()[0]
    item?.focus()
    await settle()
    expect(document.activeElement).toBe(item)
    // WebKit fires no focusout when the focused element is removed: stop focusout reaching the host, as there
    const swallow = (e: Event) => {
      e.stopImmediatePropagation()
    }
    document.addEventListener('focusout', swallow, true)
    try {
      dismissToast(toastEntries.value[0]?.id ?? '')
      for (let i = 0; i < 20; i += 1) {
        await settle()
        await new Promise((r) => setTimeout(r, 20)) // vue-sonner removes the item after its closing animation
      }
      expect(cards()).toHaveLength(0)
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      showToast({ tone: 'info', title: 'Later' })
      vi.advanceTimersByTime(TOAST_DURATION_MS)
      expect(titles()).toEqual([]) // no hold left behind
    } finally {
      document.removeEventListener('focusout', swallow, true)
    }
  })

  it('Esc with the place focus came from gone moves focus to the main region (verifier round 2, Q)', async () => {
    const w = mount(
      component(() =>
        h('div', [
          h('main', { id: 'main', tabindex: '-1' }, 'Page'),
          h('button', { id: 'gone' }, 'Gone'),
          h(ToastHost, { apple: true }),
        ]),
      ),
      { attachTo: document.body },
    )
    mounted.push(w)
    showToast({ tone: 'error', title: 'Failed' })
    await settle()
    const gone = document.getElementById('gone') as HTMLElement
    gone.focus()
    focusToasts()
    await settle()
    gone.remove()
    document.activeElement?.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
    )
    expect(document.activeElement?.id).toBe('main')
  })

  it('Esc after reaching the toasts by Tab moves focus out of them, to the main region', async () => {
    const w = mount(
      component(() => h('div', [h('main', { id: 'main', tabindex: '-1' }, 'Page'), h(ToastHost, { apple: true })])),
      { attachTo: document.body },
    )
    mounted.push(w)
    showToast({ tone: 'error', title: 'Failed' })
    await settle()
    const item = cards()[0]
    item?.focus() // as Tab does: no key, so nowhere to give focus back to
    expect(document.activeElement).toBe(item)
    item?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))
    expect(document.activeElement?.id).toBe('main')
  })

  it('focusToasts moves focus to the newest toast; Esc gives it back', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Older' })
    showToast({ tone: 'error', title: 'Newest' })
    await settle()
    const before = document.getElementById('before') as HTMLElement
    before.focus()
    expect(focusToasts()).toBe(true)
    await settle()
    const active = document.activeElement as HTMLElement
    expect(active.matches('[data-sonner-toast]')).toBe(true)
    expect(active.textContent).toContain('Newest')
    active.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))
    expect(document.activeElement).toBe(before)
  })

  it('with no toast, the key does nothing', () => {
    mountHost()
    const before = document.getElementById('before') as HTMLElement
    before.focus()
    expect(focusToasts()).toBe(false)
    expect(document.activeElement).toBe(before)
  })

  it('pressing an action from the keyboard runs it and gives focus back to where it was', async () => {
    mountHost()
    const run = vi.fn()
    showToast({ tone: 'error', title: 'Failed', action: { label: 'Try again', run } })
    await settle()
    const before = document.getElementById('before') as HTMLElement
    before.focus()
    focusToasts()
    await settle()
    const button = [...document.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent.trim() === 'Try again',
    )
    button?.focus()
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 0 })) // Enter clicks with detail 0
    expect(run).toHaveBeenCalledTimes(1)
    expect(document.activeElement).toBe(before)
  })

  it("the region's name says the key; vue-sonner's own key listener never fires", async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Failed' })
    await settle()
    expect(region()?.getAttribute('aria-label')).toMatch(/^Messages (⌥T|Alt\+T)$/) // not the bell's name (Q2)
    const field = document.createElement('input')
    document.body.append(field)
    field.focus()
    // Alt+T while typing in a field: the shell's keymap ignores it (keymap.test.ts), and vue-sonner must not take it.
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 't', code: 'KeyT', altKey: true, bubbles: true }))
    await settle()
    expect(document.activeElement).toBe(field)
  })
})

describe('[CAP-NOTIFY-TOASTS] a press on a toast marks it read (S0206)', () => {
  // CAP-NOTIFY-TOASTS's "click marks read" (S0198 moved it with BL-0331): the toast's `onRead` runs once, the first
  // time the user presses it: a click anywhere in it (the pointer), or its action or Dismiss (the keyboard reaches
  // only those). Its bell entry, where it has one, is what it marks (S0207 fills the bell from the error path).
  // "Dismiss all" and a toast closing by itself are not a press of it.
  it('a click in the toast marks it read once and leaves it open', async () => {
    mountHost()
    const onRead = vi.fn()
    showToast({ tone: 'error', title: 'Failed', body: 'Words', onRead })
    await settle()
    const body = [...(cards()[0]?.querySelectorAll('p') ?? [])].find((p) => p.textContent === 'Words')
    body?.click()
    body?.click()
    expect(onRead).toHaveBeenCalledTimes(1)
    expect(titles()).toEqual(['Failed'])
  })

  it.each(['Dismiss', 'Try again'])('pressing %s marks it read', async (name) => {
    mountHost()
    const onRead = vi.fn()
    showToast({ tone: 'error', title: 'Failed', action: { label: 'Try again', run: () => undefined }, onRead })
    await settle()
    const button = [...(cards()[0]?.querySelectorAll('button') ?? [])].find(
      (b) => b.textContent.trim() === name || b.getAttribute('aria-label') === name,
    )
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    expect(onRead).toHaveBeenCalledTimes(1)
  })

  // must-not-pass: a toast the user never pressed is not marked read
  it('"Dismiss all" and a toast closing by itself do not mark it read', async () => {
    mountHost()
    const a = vi.fn()
    const b = vi.fn()
    showToast({ tone: 'error', title: 'A', onRead: a })
    showToast({ tone: 'error', title: 'B', onRead: b })
    await settle()
    dismissAllToasts()
    vi.useFakeTimers()
    const c = vi.fn()
    showToast({ tone: 'info', title: 'C', onRead: c })
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(titles()).toEqual([])
    expect([a, b, c].map((f) => f.mock.calls.length)).toEqual([0, 0, 0])
    vi.useRealTimers()
    const d = vi.fn()
    showToast({ tone: 'error', title: 'D', onRead: d })
    await settle()
    cards()[0]?.querySelector<HTMLButtonElement>('button[aria-label="Dismiss"]')?.click()
    expect(d).toHaveBeenCalledTimes(1) // the control: a press does mark it
  })
})

describe('[CAP-NOTIFY-TOASTS] [CAP-NOTIFY-PANEL] every toast is a bell entry (S0207)', () => {
  // One recorder (the shell's): each toast shown is handed to it once, with its words and facts; a repeat of a toast on
  // screen names the record it had (the bell then updates that entry); a press on the toast marks its record read.
  function recorder() {
    const seen: { title: string; facts: unknown; again: string | null }[] = []
    const read: string[] = []
    let n = 0
    setToastRecorder((toast, again) => {
      n += 1
      const id = again?.id ?? `r${String(n)}`
      seen.push({ title: toast.title, facts: toast.facts, again: again?.id ?? null })
      return { id, read: () => read.push(id) }
    })
    return { seen, read }
  }
  // a host in every test, as vue-sonner's history would otherwise keep toasts no host drew (S0198 verifier V2)
  beforeEach(() => {
    mountHost()
  })
  afterEach(() => {
    setToastRecorder(null)
  })

  it('hands each toast to the recorder with its words and facts', () => {
    const r = recorder()
    showToast({ tone: 'info', title: 'Diagnostics copied' })
    showToast({ tone: 'error', title: 'Failed', body: 'Try again.', facts: { code: 'X', reference: 'c1' } })
    expect(r.seen).toEqual([
      { title: 'Diagnostics copied', facts: undefined, again: null },
      { title: 'Failed', facts: { code: 'X', reference: 'c1' }, again: null },
    ])
  })

  it('a repeat of a toast on screen names its record; one after it closed is new', () => {
    const r = recorder()
    showToast({ tone: 'error', title: 'Failed' })
    showToast({ tone: 'error', title: 'Failed' })
    dismissAllToasts()
    showToast({ tone: 'error', title: 'Failed' })
    expect(r.seen.map((s) => s.again)).toEqual([null, 'r1', null])
  })

  // must-not-pass: a press that does not mark the bell entry, or marks it twice
  it("a press on the toast marks its record read once, and still runs the toast's own onRead", async () => {
    const r = recorder()
    const onRead = vi.fn()
    showToast({ tone: 'error', title: 'Failed', onRead })
    await settle()
    const dismiss = cards()[0]?.querySelector<HTMLButtonElement>('button[aria-label="Dismiss"]')
    cards()[0]?.querySelector('p')?.click() // a click in the toast
    dismiss?.click()
    expect(r.read).toEqual(['r1'])
    expect(onRead).toHaveBeenCalledTimes(1)
  })

  it('with no recorder a toast still shows', () => {
    showToast({ tone: 'info', title: 'Alone' })
    expect(titles()).toEqual(['Alone'])
  })
})

// S0302 (BL-0477; S0270 verifier Q1): in a hidden window the browser runs no animation frames, so vue-sonner's items
// never leave the page and their ids stay busy. Toasts raised meanwhile are kept in the store and handed over only once
// the window is shown again, so a recurring error makes no new id while hidden. Must not pass: a new id in vue-sonner's
// never-trimmed history for each repeat (INV-10).
describe('[INV-10] toasts while the window is hidden (BL-0477)', () => {
  const setHidden = (hidden: boolean): void => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => (hidden ? 'hidden' : 'visible'),
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }
  afterEach(() => {
    setHidden(false)
    Reflect.deleteProperty(document, 'visibilityState')
  })

  it('the same error raised 100 times with no frames makes at most a few ids; shown again, it reads ×100', async () => {
    mountHost()
    showToast({ tone: 'error', title: 'Shown before' })
    await settle()
    const frames: FrameRequestCallback[] = []
    const rafs = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      frames.push(cb)
      return frames.length
    })
    setHidden(true)
    const before = sonner.getHistory().length
    for (let i = 0; i < 100; i += 1) {
      showToast({ tone: 'error', title: 'Could not reach the sidecar' })
      await settle()
    }
    expect(sonner.getHistory().length - before).toBeLessThanOrEqual(2)
    expect(cards().some((c) => c.textContent.includes('Could not reach the sidecar'))).toBe(false)
    // shown again: frames run, and the toast is drawn once with its count
    rafs.mockRestore()
    for (const cb of frames.splice(0)) requestAnimationFrame(cb)
    setHidden(false)
    await settle()
    const drawn = cards().filter((c) => c.textContent.includes('Could not reach the sidecar'))
    expect(drawn).toHaveLength(1)
    expect(drawn[0]?.querySelector('p span[aria-hidden="true"]')?.textContent.trim()).toBe('×100')
    expect(titles()).toEqual(['Could not reach the sidecar', 'Shown before'])
  })

  it('distinct errors while hidden: only the ones the store holds are drawn once shown, oldest first', async () => {
    mountHost()
    setHidden(true)
    const before = sonner.getHistory().length
    for (let i = 0; i < 40; i += 1) showToast({ tone: 'error', title: `E${String(i)}` })
    await settle()
    expect(sonner.getHistory().length - before).toBe(0)
    // the hand-over order (fix round 1, F2): oldest first, so the stack opens newest in front (the stack's test)
    const handed: string[] = []
    const custom = vi.spyOn(sonner, 'custom')
    setHidden(false)
    await settle()
    for (const call of custom.mock.calls)
      handed.push((call[1]?.componentProps as { entry: { title: string } } | undefined)?.entry.title ?? '')
    expect(handed).toEqual(['E35', 'E36', 'E37', 'E38', 'E39'])
    expect(
      cards()
        .map((c) => c.textContent.trim().split(/\s/)[0])
        .sort(),
    ).toEqual(['E35', 'E36', 'E37', 'E38', 'E39'])
  })
})

// S0302 fix round 1 (verifier F1, Medium (a)): a toast is handed over only to a host that is showing; one raised before
// any host, or held by a host that went, is drawn by the next host once the window is shown, even when that host
// mounts or takes over while the window is hidden. Must not pass: the toast in the store and the bell, never drawn.
describe('[INV-10] [L9-13] a host that arrives while the window is hidden (BL-0477, fix round 1)', () => {
  const setHidden = (hidden: boolean): void => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => (hidden ? 'hidden' : 'visible'),
    })
    document.dispatchEvent(new Event('visibilitychange'))
  }
  afterEach(() => {
    setHidden(false)
    Reflect.deleteProperty(document, 'visibilityState')
  })

  it('a toast raised before the host mounts, the host mounting while hidden: drawn once shown (verifier V1)', async () => {
    setHidden(true)
    showToast({ tone: 'error', title: 'Early' })
    await settle()
    mountHost()
    await settle()
    expect(cards()).toHaveLength(0)
    setHidden(false)
    await settle()
    expect(cards().map((c) => c.textContent)).toEqual([expect.stringContaining('Early')])
  })

  it('a second host taking over while hidden draws, once shown, the toasts the first one had drawn', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const first = mountHost()
    mountHost()
    showToast({ tone: 'error', title: 'Before the take-over' })
    await settle()
    expect(cards()).toHaveLength(1)
    setHidden(true)
    first.unmount()
    await settle()
    setHidden(false)
    await settle()
    expect(cards().map((c) => c.textContent)).toEqual([expect.stringContaining('Before the take-over')])
  })
})
