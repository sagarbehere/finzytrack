// [L9-01] [L9-02] [INV-16] [INV-33] One confirmation pattern (ADR-0035; S0197): `useConfirm()` asks, the one
// `ConfirmHost` shows the question with ConfirmDialog (S0195's look) as an alert dialog. The answer is true only from a
// press of the action; every other end (Esc, the safe button, an outside click, the caller unmounting, a second
// question, no host) is false. Focus starts on the safe button and returns to the opener.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref, type VNodeChild } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import { useConfirm, type ConfirmOptions } from '../../../src/components/app/useConfirm'

const DELETE: ConfirmOptions = {
  title: 'Delete 3 transactions?',
  body: 'They are removed from the ledger.',
  action: 'Delete',
  destructive: true,
}

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

type Confirm = ReturnType<typeof useConfirm>

// One component call site in this file (vue/one-component-per-file): every test builds its parts from it.
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })
const attach = (setup: () => () => VNodeChild): VueWrapper => {
  const wrapper = mount(component(setup), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

/** A page that asks (its own `useConfirm`) beside the one host; `opener` is a plain focusable element. */
function mountPage(extra: () => VNodeChild = () => null): { confirm: Confirm; wrapper: VueWrapper } {
  let confirm: Confirm | undefined
  const Page = component(() => {
    confirm = useConfirm()
    return () => h('div', [h('a', { href: '#x', id: 'opener' }, 'Open'), extra()])
  })
  const wrapper = attach(() => () => [h(Page), h(ConfirmHost)])
  if (!confirm) throw new Error('no confirm')
  return { confirm, wrapper }
}

const dialog = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
const buttons = () => [...(dialog()?.querySelectorAll('button') ?? [])]
const press = (label: string) => {
  const b = buttons().find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
}
const escape = () => {
  ;(document.activeElement ?? document.body).dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
  )
}
const opener = () => document.getElementById('opener') as HTMLElement

describe('[CAP-UI-CONFIRM] [L9-01] [INV-16] [INV-33] a confirmation', () => {
  it('is an alert dialog with the title, the body, the safe button first and focused, then the action', async () => {
    const { confirm } = mountPage()
    void confirm(DELETE)
    await flushPromises()
    expect(dialog()?.textContent).toContain('Delete 3 transactions?')
    expect(dialog()?.textContent).toContain('They are removed from the ledger.')
    expect(buttons().map((b) => b.textContent.trim())).toEqual(['Cancel', 'Delete'])
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    // the destructive action is our DestructiveButton (the app's focus ring), the neutral one the primary button
    expect(buttons()[1]?.className).toContain('bg-destructive')
  })

  it('answers true only from a press of the action', async () => {
    const { confirm } = mountPage()
    const answer = confirm(DELETE)
    await flushPromises()
    press('Delete')
    expect(await answer).toBe(true)
    await flushPromises()
    expect(dialog()).toBeNull()
  })

  it('answers false on the safe button, on Esc and on an outside click', async () => {
    const { confirm } = mountPage()
    const one = confirm(DELETE)
    await flushPromises()
    press('Cancel')
    expect(await one).toBe(false)

    const two = confirm(DELETE)
    await flushPromises()
    escape()
    expect(await two).toBe(false)

    const three = confirm(DELETE)
    await flushPromises()
    // Reka listens for an outside press from one timer tick after the dialog opens
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    const outside = new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0 })
    opener().dispatchEvent(outside)
    await flushPromises()
    expect(await three).toBe(false)
    expect(dialog()).toBeNull()
  })

  it("uses the caller's safe words and the primary button for a neutral question", async () => {
    const { confirm } = mountPage()
    void confirm({ title: 'Mark 2 rows as checked?', action: 'Mark as checked', safe: 'Not now' })
    await flushPromises()
    expect(buttons().map((b) => b.textContent.trim())).toEqual(['Not now', 'Mark as checked'])
    expect(buttons()[1]?.className).not.toContain('bg-destructive')
    expect(document.activeElement?.textContent.trim()).toBe('Not now')
  })

  it('gives focus back to the element that had it when the question opened', async () => {
    const { confirm } = mountPage()
    opener().focus()
    const answer = confirm(DELETE)
    await flushPromises()
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    escape()
    await answer
    await flushPromises()
    expect(document.activeElement).toBe(opener())
  })
})

describe('[L9-02] one question at a time, answered once', () => {
  // S0197 verifier V1: a double click whose first click answers yes, when the caller asks a follow-up at once: the
  // second click lands on the follow-up's action under the pointer. Chromium and WebKit give that click detail 2.
  it('a double click answers one question: the second click does not answer a follow-up yes', async () => {
    const { confirm } = mountPage()
    const did: string[] = []
    const flow = (async () => {
      if (!(await confirm(DELETE))) return
      did.push('first yes')
      if (await confirm({ title: 'Also delete the 2 linked prices?', action: 'Delete', destructive: true }))
        did.push('second yes')
      else did.push('second no')
    })()
    await flushPromises()
    const click = (detail: number) => {
      const b = buttons().find((x) => x.textContent.trim() === 'Delete')
      if (!b) throw new Error('no Delete')
      b.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail }))
    }
    click(1) // the first click of the double click
    await flushPromises() // the follow-up opens between the two clicks
    expect(dialog()?.textContent).toContain('Also delete the 2 linked prices?')
    click(2) // the second click, on the follow-up's Delete
    await flushPromises()
    expect(dialog()?.textContent).toContain('Also delete the 2 linked prices?') // still asking
    press('Cancel')
    await flow
    expect(did).toEqual(['first yes', 'second no'])
  })

  it('a key press (detail 0) and a single click (detail 1) on the action answer yes @regression-guard', async () => {
    const { confirm } = mountPage()
    for (const detail of [0, 1]) {
      const answer = confirm(DELETE)
      await flushPromises()
      buttons()
        .find((x) => x.textContent.trim() === 'Delete')
        ?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail }))
      expect(await answer).toBe(true)
      await flushPromises()
    }
  })

  it('answers a second question false at once while one is open, and never shows it', async () => {
    const { confirm } = mountPage()
    const first = confirm(DELETE)
    await flushPromises()
    const second = await confirm({ title: 'Replace price?', action: 'Replace' })
    expect(second).toBe(false)
    await flushPromises()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    expect(dialog()?.textContent).toContain('Delete 3 transactions?')
    press('Delete')
    expect(await first).toBe(true)
  })

  it('takes one answer: a second press on the closing dialog answers nothing more', async () => {
    const { confirm } = mountPage()
    const answer = confirm(DELETE)
    await flushPromises()
    const del = buttons().find((b) => b.textContent.trim() === 'Delete')
    const cancel = buttons().find((b) => b.textContent.trim() === 'Cancel')
    del?.click()
    cancel?.click()
    expect(await answer).toBe(true)
    // and the next question is a new one, shown and answered on its own
    const next = confirm({ title: 'Replace price?', action: 'Replace' })
    await flushPromises()
    expect(dialog()?.textContent).toContain('Replace price?')
    press('Cancel')
    expect(await next).toBe(false)
  })

  it('closes a question with false when the component that asked unmounts', async () => {
    const show = ref(true)
    let confirm: Confirm | undefined
    const Asker = component(() => {
      confirm = useConfirm()
      return () => h('p', 'asker')
    })
    attach(() => () => [show.value ? h(Asker) : null, h(ConfirmHost)])
    const answer = confirm?.(DELETE)
    await flushPromises()
    expect(dialog()).not.toBeNull()
    show.value = false // a switch or a page change replaces the page
    await flushPromises()
    expect(await answer).toBe(false)
    expect(dialog()).toBeNull()
  })

  it('answers false, with an error in the console, when no host is mounted', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    let confirm: Confirm | undefined
    attach(() => {
      confirm = useConfirm()
      return () => h('p', 'no host')
    })
    expect(await confirm?.(DELETE)).toBe(false)
    expect(error).toHaveBeenCalled()
  })

  it('renders the question once when a second host is mounted by mistake', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const { confirm } = mountPage(() => h(ConfirmHost))
    void confirm(DELETE)
    await flushPromises()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    expect(error).toHaveBeenCalled()
  })

  it('answers an open question false when the host unmounts', async () => {
    const { confirm, wrapper } = mountPage()
    const answer = confirm(DELETE)
    await flushPromises()
    expect(dialog()).not.toBeNull()
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    expect(await answer).toBe(false)
  })

  // S0197 verifier V4: a host refused while another was mounted takes over when that one unmounts.
  it('a second host shows the questions once the first one unmounts', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const showFirst = ref(true)
    let confirm: Confirm | undefined
    const Asker = component(() => {
      confirm = useConfirm()
      return () => h('p', 'page')
    })
    attach(() => () => [showFirst.value ? h(ConfirmHost, { key: 'a' }) : null, h(ConfirmHost, { key: 'b' }), h(Asker)])
    showFirst.value = false
    await flushPromises()
    const answer = confirm?.(DELETE)
    await flushPromises()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    press('Delete')
    expect(await answer).toBe(true)
  })

  // S0197 verifier round 2, F2: only the showing host's leaving answers the open question.
  it('a host that is not showing questions leaves the open question alone when it unmounts', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const showSecond = ref(true)
    let confirm: Confirm | undefined
    const Asker = component(() => {
      confirm = useConfirm()
      return () => h('p', 'page')
    })
    attach(() => () => [h(ConfirmHost, { key: 'a' }), showSecond.value ? h(ConfirmHost, { key: 'b' }) : null, h(Asker)])
    await flushPromises()
    let settled: boolean | null = null
    void confirm?.(DELETE).then((a) => (settled = a))
    await flushPromises()
    showSecond.value = false
    await flushPromises()
    expect(settled).toBeNull()
    expect(dialog()).not.toBeNull()
  })

  // S0197 verifier V5: with no body there is no description, and nothing points at one.
  it('a question with no body has no aria-describedby and Reka gives no warning', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    const { confirm } = mountPage()
    void confirm({ title: 'Replace price?', action: 'Replace' })
    await flushPromises()
    expect(dialog()?.hasAttribute('aria-describedby')).toBe(false)
    expect(warn.mock.calls.flat().join(' ')).not.toContain('Description')
    press('Cancel')
    await flushPromises()
    void confirm(DELETE)
    await flushPromises()
    const described = dialog()?.getAttribute('aria-describedby') ?? 'missing'
    expect(document.getElementById(described)?.textContent).toBe('They are removed from the ledger.')
  })

  // S0197 verifier V3: a caller can end its own question.
  it('an aborted signal ends the question with false', async () => {
    const { confirm } = mountPage()
    const controller = new AbortController()
    const answer = confirm(DELETE, { signal: controller.signal })
    await flushPromises()
    expect(dialog()).not.toBeNull()
    controller.abort()
    expect(await answer).toBe(false)
    await flushPromises()
    expect(dialog()).toBeNull()
    expect(await confirm(DELETE, { signal: controller.signal })).toBe(false) // already aborted: never shown
  })

  it('lets the next host show questions after the first one unmounts', async () => {
    const first = mountPage()
    first.wrapper.unmount()
    mounted.splice(mounted.indexOf(first.wrapper), 1)
    const { confirm } = mountPage()
    const answer = confirm(DELETE)
    await flushPromises()
    expect(dialog()).not.toBeNull()
    press('Delete')
    expect(await answer).toBe(true)
  })
})
