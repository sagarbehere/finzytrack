// [L9-13] [L9.M-2] A toast raised while a modal dialog is open (ADR-0035: "mounted outside anything a dialog makes
// inert, with a test that a toast raised inside a dialog is announced and clickable"; the owner's pick D6i,
// 2026-12-01). Reka hides everything outside an open modal dialog from assistive technology (`aria-hidden`), except
// live regions present when it opened; the toast host is one, so the toast is announced. A click on a toast is
// outside the dialog: it must neither close a form dialog (nor ask to discard it) nor answer a confirmation. The
// pointer-events half (Reka sets `pointer-events: none` on the body) needs a real browser: e2e-gallery/toasts.spec.ts.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, onMounted, ref, type VNodeChild } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import DialogShell from '../../../src/components/app/DialogShell.vue'
import ToastHost from '../../../src/components/app/ToastHost.vue'
import { useConfirm } from '../../../src/components/app/useConfirm'
import { dismissAllToasts, showToast, TOAST_DURATION_MS, toastEntries } from '../../../src/components/app/useToasts'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

// One component call site in this file (vue/one-component-per-file).
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })
const attach = (setup: () => () => VNodeChild) => {
  mounted.push(mount(component(setup), { attachTo: document.body }))
}

const settle = async () => {
  await flushPromises()
  await nextTick()
  await new Promise((r) => setTimeout(r, 20))
  await flushPromises()
}

/** A real pointer press on `el`: Reka's outside-click layer listens for `pointerdown`, then the click follows. */
function pointerClick(el: Element): void {
  el.dispatchEvent(
    new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0, pointerType: 'mouse' }),
  )
  el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, cancelable: true, button: 0, pointerType: 'mouse' }))
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, detail: 1 }))
}

const hidden = (el: Element | null) => el === null || el.closest('[aria-hidden="true"], [inert]') !== null
const toastButton = (label: string) =>
  [...document.querySelectorAll<HTMLElement>('[data-sonner-toast] button')].find((b) => b.textContent.trim() === label)

describe('[L9-13] [L9.M-2] a toast over an open form dialog', () => {
  function mountForm(): { open: ReturnType<typeof ref<boolean>> } {
    const open = ref(true)
    attach(
      () => () =>
        h('div', [
          h('p', 'The page'),
          h(
            DialogShell,
            { open: open.value, 'onUpdate:open': (v: boolean) => (open.value = v), title: 'Edit budget', dirty: true },
            { default: () => h('label', ['Amount', h('input', { value: '5' })]) },
          ),
          h(ConfirmHost),
          h(ToastHost, { apple: true }),
        ]),
    )
    return { open }
  }

  it('is announced: the live region is not hidden by the dialog, and holds the toast', async () => {
    mountForm()
    await settle()
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    expect(document.querySelector('main, p')?.closest('[aria-hidden="true"]')).not.toBeNull() // the page is hidden
    showToast({ tone: 'error', title: 'Could not load the accounts', action: { label: 'Try again', run: () => {} } })
    await settle()
    const live = document.querySelector('section[aria-live="polite"]')
    expect(hidden(live)).toBe(false)
    expect(live?.textContent).toContain('Could not load the accounts')
  })

  it('is clickable: its action runs, the dialog stays open and no discard question is asked', async () => {
    const { open } = mountForm()
    await settle()
    const run = vi.fn()
    showToast({ tone: 'error', title: 'Could not load the accounts', action: { label: 'Try again', run } })
    await settle()
    const action = toastButton('Try again')
    expect(action).toBeDefined()
    if (action) pointerClick(action)
    await settle()
    expect(run).toHaveBeenCalledTimes(1)
    expect(open.value).toBe(true)
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
  })

  it("its Dismiss and the host's Dismiss all leave the dialog open too", async () => {
    const { open } = mountForm()
    await settle()
    showToast({ tone: 'error', title: 'A' })
    showToast({ tone: 'error', title: 'B' })
    await settle()
    const dismiss = document.querySelector('[data-sonner-toast] button[aria-label="Dismiss"]')
    if (dismiss) pointerClick(dismiss)
    await settle()
    expect(open.value).toBe(true)
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    showToast({ tone: 'error', title: 'C' })
    await settle()
    const all = [...document.querySelectorAll('button')].find((b) => b.textContent.startsWith('Dismiss all'))
    expect(all).toBeDefined()
    if (all) pointerClick(all)
    await settle()
    expect(toastEntries.value).toHaveLength(0)
    expect(open.value).toBe(true)
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
  })

  it('a click on the page outside both still asks to discard (the guard is only for toasts) @regression-guard', async () => {
    mountForm()
    await settle()
    const page = document.querySelector('p')
    if (page) pointerClick(page)
    await settle()
    expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain('Discard unsaved changes?')
  })
})

describe('[L9-13] toasts shown before the dialog opened', () => {
  it('stay visible to assistive technology, "Dismiss all" with them', async () => {
    const open = ref(false)
    attach(
      () => () =>
        h('div', [
          h('p', 'The page'),
          h(DialogShell, { open: open.value, 'onUpdate:open': (v: boolean) => (open.value = v), title: 'Edit budget' }),
          h(ConfirmHost),
          h(ToastHost, { apple: true }),
        ]),
    )
    showToast({ tone: 'error', title: 'A' })
    showToast({ tone: 'error', title: 'B' })
    await settle()
    open.value = true
    await settle()
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    const all = [...document.querySelectorAll('button')].find((b) => b.textContent.startsWith('Dismiss all'))
    expect(all).toBeDefined()
    expect(hidden(all ?? null)).toBe(false)
    expect(hidden(document.querySelector('[data-sonner-toast]'))).toBe(false)
  })
})

describe('[L9-13] [INV-16] a toast over an open confirmation', () => {
  it('a click on the toast does not answer the question', async () => {
    let answer: boolean | undefined
    const Page = component(() => {
      const confirm = useConfirm()
      // asked once the host is mounted (a question with no host answers false at once)
      onMounted(() => {
        void confirm({ title: 'Delete 3 transactions?', action: 'Delete', destructive: true }).then((a) => {
          answer = a
        })
      })
      return () => h('p', 'The page')
    })
    attach(() => () => h('div', [h(ConfirmHost), h(ToastHost, { apple: true }), h(Page)]))
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    const run = vi.fn()
    showToast({ tone: 'error', title: 'Failed', action: { label: 'Try again', run } })
    await settle()
    const action = toastButton('Try again')
    if (action) pointerClick(action)
    await settle()
    expect(run).toHaveBeenCalledTimes(1)
    expect(answer).toBeUndefined()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
  })
})

describe("[L9-13] an open confirmation holds the toasts' timers (D4b, D6i; S0198 verifier V4)", () => {
  it('a timed toast waits while a question is open, and runs its whole time once it is answered', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const step = async () => {
      for (let i = 0; i < 8; i += 1) {
        await flushPromises()
        await nextTick()
        await vi.advanceTimersByTimeAsync(1)
      }
    }
    let ask: (() => Promise<boolean>) | undefined
    const Page = component(() => {
      const confirm = useConfirm()
      ask = () => confirm({ title: 'Delete 3 transactions?', action: 'Delete', destructive: true })
      return () => h('p', 'The page')
    })
    attach(() => () => h('div', [h(ConfirmHost), h(Page)]))
    await step()
    const answer = ask?.()
    await step()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    showToast({ tone: 'success', title: 'Prices updated' })
    vi.advanceTimersByTime(TOAST_DURATION_MS * 3)
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Prices updated'])
    const cancel = [...document.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button')].find(
      (b) => b.textContent.trim() === 'Cancel',
    )
    cancel?.click()
    expect(await answer).toBe(false)
    await step()
    vi.advanceTimersByTime(TOAST_DURATION_MS)
    expect(toastEntries.value).toEqual([])
    vi.useRealTimers()
  })
})
