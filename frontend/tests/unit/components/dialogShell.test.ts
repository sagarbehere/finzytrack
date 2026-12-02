// [L9-03] [L9-04] [INV-33] The one dialog shell (ADR-0035; S0197): every close request (Esc, an outside click, the
// close button, the footer's `close`) takes one path. While `busy` it is ignored; while `dirty` it asks "Discard unsaved
// changes?" through `useConfirm` (Cancel focused) and closes only on Discard, so a typed draft is never dropped by a
// stray Esc or click; otherwise it closes.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref, type VNodeChild } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import DialogShell from '../../../src/components/app/DialogShell.vue'
import { DISCARD_CHANGES } from '../../../src/components/app/useConfirm'
import { hasUnsavedChanges } from '../../../src/components/app/useUnsavedGuard'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

// One component call site in this file (vue/one-component-per-file).
const attach = (render: () => VNodeChild): VueWrapper => {
  const wrapper = mount(defineComponent({ setup: () => render }), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

/** A form dialog beside the one host, opened from a plain focusable opener. */
async function mountForm(state: { dirty?: boolean; busy?: boolean } = {}) {
  const open = ref(true)
  const dirty = ref(state.dirty ?? false)
  const busy = ref(state.busy ?? false)
  attach(() => [
    h('a', { href: '#x', id: 'opener' }, 'Edit budget'),
    h(
      DialogShell,
      {
        open: open.value,
        title: 'Edit budget',
        description: 'Groceries, monthly',
        dirty: dirty.value,
        busy: busy.value,
        'onUpdate:open': (v: boolean) => (open.value = v),
      },
      {
        default: () => h('textarea', { id: 'note', 'aria-label': 'Note' }),
        footer: ({ close }: { close: () => void }) =>
          h('a', { href: '#c', id: 'footer-cancel', onClick: close }, 'Close form'),
      },
    ),
    h(ConfirmHost),
  ])
  await flushPromises()
  return { open, dirty, busy }
}

const shell = () => document.querySelector<HTMLElement>('[role="dialog"]')
const question = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
const escape = () => {
  ;(document.activeElement ?? document.body).dispatchEvent(
    new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }),
  )
}
/** A pointer press outside the dialog. Reka starts listening for it one timer tick after the dialog opens (so the
 * press that opened it is not taken as outside), so the press waits for that tick first. */
const outside = async (): Promise<void> => {
  await new Promise((resolve) => window.setTimeout(resolve, 0))
  document
    .getElementById('opener')
    ?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0 }))
}
/** A sync action as the tables' async one (each row's action is awaited: the outside press waits a tick). */
const act =
  (f: () => void): (() => Promise<void>) =>
  () => {
    f()
    return Promise.resolve()
  }
const closeButton = () => {
  const b = [...(shell()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === 'Close')
  if (!b) throw new Error('no close button')
  return b
}
const answer = (label: string) => {
  const b = [...(question()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
}

describe('[L9-04] the dialog shell', () => {
  it('draws the title and description, the content and the footer, and focuses inside', async () => {
    await mountForm()
    expect(shell()?.textContent).toContain('Edit budget')
    expect(shell()?.textContent).toContain('Groceries, monthly')
    expect(shell()?.querySelector('#note')).not.toBeNull()
    expect(shell()?.querySelector('#footer-cancel')).not.toBeNull()
    expect(shell()?.contains(document.activeElement)).toBe(true)
  })

  it.each([
    ['Esc', act(escape)],
    ['an outside click', outside],
    [
      'the close button',
      act(() => {
        closeButton().click()
      }),
    ],
    ["the footer's close", act(() => document.getElementById('footer-cancel')?.click())],
  ])('closes on %s when nothing is typed, asking nothing', async (_label, perform) => {
    const { open } = await mountForm()
    await perform()
    await flushPromises()
    expect(question()).toBeNull()
    expect(open.value).toBe(false)
  })
})

describe('[L9-03] a typed draft is not dropped by a stray close', () => {
  it.each([
    ['Esc', act(escape)],
    ['an outside click', outside],
    [
      'the close button',
      act(() => {
        closeButton().click()
      }),
    ],
    ["the footer's close", act(() => document.getElementById('footer-cancel')?.click())],
  ])('asks on %s while dirty; Cancel keeps the dialog and the text, Discard closes', async (_label, perform) => {
    const { open } = await mountForm({ dirty: true })
    const note = document.getElementById('note') as HTMLTextAreaElement
    note.value = 'rent goes up in March'
    note.focus()
    await perform()
    await flushPromises()
    expect(question()?.textContent).toContain(DISCARD_CHANGES.title)
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    answer('Cancel')
    await flushPromises()
    expect(question()).toBeNull()
    expect(open.value).toBe(true)
    expect((document.getElementById('note') as HTMLTextAreaElement).value).toBe('rent goes up in March')
    expect(document.activeElement).toBe(document.getElementById('note')) // focus back where it was in the form

    await perform()
    await flushPromises()
    answer('Discard')
    await flushPromises()
    expect(open.value).toBe(false)
  })

  it('asks the one discard question: its words, Discard destructive', async () => {
    await mountForm({ dirty: true })
    escape()
    await flushPromises()
    const words = question()?.textContent ?? ''
    expect(DISCARD_CHANGES).toEqual({
      title: 'Discard unsaved changes?',
      body: 'Your changes are not saved yet.',
      action: 'Discard',
      safe: 'Cancel',
      destructive: true,
    })
    expect(words).toContain('Your changes are not saved yet.')
    const discard = [...(question()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.trim() === 'Discard')
    expect(discard?.className).toContain('bg-destructive')
  })

  it('asks once: a second close request while it asks adds nothing', async () => {
    const { open } = await mountForm({ dirty: true })
    closeButton().click()
    await flushPromises()
    document.getElementById('footer-cancel')?.click() // the question is modal; a programmatic second request
    await flushPromises()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    answer('Discard')
    await flushPromises()
    expect(open.value).toBe(false)
    expect(question()).toBeNull()
  })

  it('closes without asking once the form is clean again', async () => {
    const { open, dirty } = await mountForm({ dirty: true })
    dirty.value = false
    await flushPromises()
    escape()
    await flushPromises()
    expect(question()).toBeNull()
    expect(open.value).toBe(false)
  })
})

describe('[L9-03] the question and the form end together, and focus goes home', () => {
  // S0197 verifier V3: a caller closing a dirty form while it asks also ends the question.
  it('a caller that closes the form while the discard question is open ends the question', async () => {
    const { open } = await mountForm({ dirty: true })
    escape()
    await flushPromises()
    expect(question()).not.toBeNull()
    open.value = false // a save finished, a server event
    await flushPromises()
    expect(shell()).toBeNull()
    expect(question()).toBeNull()
  })

  it('after Discard, focus returns to the element that opened the form @regression-guard', async () => {
    const open = ref(false)
    attach(() => [
      h('a', { href: '#x', id: 'opener', onClick: () => (open.value = true) }, 'Edit budget'),
      h(
        DialogShell,
        { open: open.value, title: 'Edit budget', dirty: true, 'onUpdate:open': (v: boolean) => (open.value = v) },
        { default: () => h('textarea', { id: 'note', 'aria-label': 'Note' }) },
      ),
      h(ConfirmHost),
    ])
    const opener = document.getElementById('opener') as HTMLElement
    opener.focus()
    opener.click()
    await flushPromises()
    expect(shell()?.contains(document.activeElement)).toBe(true)
    escape()
    await flushPromises()
    answer('Discard')
    await flushPromises()
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    await flushPromises()
    expect(open.value).toBe(false)
    expect(document.activeElement).toBe(opener)
  })

  // S0197 verifier V5
  it('a dialog with no description has no aria-describedby and Reka gives no warning', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    attach(() => h(DialogShell, { open: true, title: 'Edit budget' }, () => 'x'))
    await flushPromises()
    expect(shell()?.hasAttribute('aria-describedby')).toBe(false)
    expect(warn.mock.calls.flat().join(' ')).not.toContain('Description')
  })
})

describe('[L9-04] a busy dialog', () => {
  it.each([
    ['Esc', act(escape)],
    ['an outside click', outside],
    [
      'the close button',
      act(() => {
        closeButton().click()
      }),
    ],
  ])('ignores %s while busy, dirty or not, and asks nothing', async (_label, perform) => {
    const { open } = await mountForm({ busy: true, dirty: true })
    await perform()
    await flushPromises()
    expect(question()).toBeNull()
    expect(open.value).toBe(true)
    expect(shell()?.getAttribute('aria-busy')).toBe('true')
  })
})

// [BL-0350] S0197 verifier round 2, F1: a second close request while the question is open used to replace the shell's
// abort controller, so a caller that then closed the form left the question on screen with no form behind it.
describe('[BL-0350] [CAP-UI-UNSAVED-GUARD] a second close request and the guard', () => {
  it('a second close request while it asks, then the caller closes the form: no question is left', async () => {
    const { open } = await mountForm({ dirty: true })
    closeButton().click()
    await flushPromises()
    document.getElementById('footer-cancel')?.click() // the second request (modal question: from code)
    await flushPromises()
    expect(question()).not.toBeNull()
    open.value = false // a save finished
    await flushPromises()
    expect(shell()).toBeNull()
    expect(question()).toBeNull()
  })

  it('an open dirty dialog counts as unsaved changes for a reload, a route leave and a switch; closed or clean, not', async () => {
    const { open, dirty } = await mountForm({ dirty: true })
    expect(hasUnsavedChanges.value).toBe(true)
    dirty.value = false
    await flushPromises()
    expect(hasUnsavedChanges.value).toBe(false)
    dirty.value = true
    open.value = false
    await flushPromises()
    expect(hasUnsavedChanges.value).toBe(false)
  })
})

describe('[INV-33] a dialog to read starts on its last footer button (S0207)', () => {
  async function mountRead(startOnLast: boolean) {
    attach(() =>
      h(
        DialogShell,
        { open: true, title: 'Ledger errors', startOnLast },
        {
          default: () => h('p', 'Twelve errors'),
          footer: () => [h('button', { id: 'copy' }, 'Copy'), h('button', { id: 'close' }, 'Close')],
        },
      ),
    )
    await flushPromises()
  }

  it('with startOnLast, focus starts on Close', async () => {
    await mountRead(true)
    expect(document.activeElement?.id).toBe('close')
  })

  it('without it, focus starts on the first focusable element, as before @regression-guard', async () => {
    await mountRead(false)
    expect(document.activeElement?.id).toBe('copy')
  })
})
