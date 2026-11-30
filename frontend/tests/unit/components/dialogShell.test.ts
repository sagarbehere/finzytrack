// [L9-03] [L9-04] [INV-33] The one dialog shell (ADR-0035; S0197): every close request (Esc, an outside click, the
// close button, the footer's `close`) takes one path. While `busy` it is ignored; while `dirty` it asks "Discard unsaved
// changes?" through `useConfirm` (Cancel focused) and closes only on Discard, so a typed draft is never dropped by a
// stray Esc or click; otherwise it closes.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import DialogShell from '../../../src/components/app/DialogShell.vue'
import { DISCARD_CHANGES } from '../../../src/components/app/useConfirm'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

/** A form dialog beside the one host, opened from a plain focusable opener. */
async function mountForm(state: { dirty?: boolean; busy?: boolean } = {}) {
  const open = ref(true)
  const dirty = ref(state.dirty ?? false)
  const busy = ref(state.busy ?? false)
  const wrapper = mount(
    defineComponent({
      setup: () => () => [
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
      ],
    }),
    { attachTo: document.body },
  )
  mounted.push(wrapper)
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
