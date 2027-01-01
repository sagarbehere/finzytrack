// [INV-33] [CAP-TXN-OPLOG] [CAP-TXN-SAVE] S1066 (A-transactions TS18, round 1 V7, V8): the draft's bottom bar. Its
// words are its page's (Δ1, R2-D37); a control that cannot act says why on screen and acts on no press (R2-D26, R2-T6);
// "3 steps" opens the Steps popover, newest first, each with its own Undo, ↑ ↓ moving between them (R2-D16).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import SaveBar from '../../../src/components/app/SaveBar.vue'
import { draftDotOf, setDraftDot } from '../../../src/components/app/draftDot'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

function bar(over: Record<string, unknown> = {}) {
  const w = mount(SaveBar, {
    attachTo: document.body,
    props: {
      stepsLabel: '2 steps',
      summary: '3 transactions changed · nothing is saved yet',
      steps: [
        { id: 's2', label: 'Payee · 2 txns', undo: null },
        { id: 's1', label: 'Account · 1 txn', undo: 'A later step changed these cells. Undo it first.' },
      ],
      saveLabel: 'Save 3 transactions',
      saveKeys: { text: '⌘S', aria: 'Meta+S' },
      ...over,
    },
  })
  mounted.push(w)
  return w
}
const button = (w: VueWrapper, name: RegExp) => w.findAll('button').find((b) => name.test(b.text()))

describe('[CAP-TXN-SAVE] SaveBar', () => {
  it('S1073 (R2-D11): the page’s notice line under the draft’s line; none when the page gives none', () => {
    const line = 'Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction works.'
    const w = bar({ notice: line })
    expect(w.find('[data-slot="notice"]').text()).toBe(line)
    expect(w.text().indexOf('Draft:')).toBeLessThan(w.text().indexOf(line))
    expect(bar().find('[data-slot="notice"]').exists()).toBe(false)
  })

  it('says the page’s words, in board 4’s order', () => {
    const w = bar()
    const text = w.text()
    expect(text).toContain('Draft:')
    expect(text).toContain('2 steps')
    expect(text).toContain('3 transactions changed · nothing is saved yet')
    expect(text.indexOf('Discard…')).toBeLessThan(text.indexOf('Review…'))
    expect(text.indexOf('Review…')).toBeLessThan(text.indexOf('Save 3 transactions'))
    expect(w.find('section').attributes('aria-label')).toBe('Draft: 2 steps')
  })

  it('a control that cannot act says why and emits nothing; must not pass: a disabled Discard that discards', async () => {
    const w = bar({ discardDisabled: 'A save is running. Wait for it to finish.', status: 'Saving…' })
    expect(w.text()).toContain('A save is running. Wait for it to finish.')
    expect(w.text()).toContain('Saving…')
    const discard = button(w, /^Discard/)
    expect(discard?.attributes('aria-disabled')).toBe('true')
    await discard?.trigger('click')
    expect(w.emitted('discard')).toBeUndefined()
    await button(w, /^Save 3/)?.trigger('click')
    expect(w.emitted('save')).toHaveLength(1)
  })

  it('the Steps popover: newest first, each step’s Undo, a refused one says why; ↑ ↓ move between them (V8)', async () => {
    const w = bar()
    await button(w, /^2 steps/)?.trigger('click')
    await flushPromises()
    const undos = [...document.body.querySelectorAll<HTMLButtonElement>('button[aria-label^="Undo "]')]
    expect(undos.map((b) => b.getAttribute('aria-label'))).toEqual(['Undo Payee · 2 txns', 'Undo Account · 1 txn'])
    expect(document.body.textContent).toContain('A later step changed these cells. Undo it first.')
    undos[0]?.focus()
    undos[0]?.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true, cancelable: true }))
    expect(document.activeElement).toBe(undos[1])
    undos[1]?.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true, cancelable: true }))
    expect(document.activeElement).toBe(undos[0])
    undos[0]?.click()
    undos[1]?.click()
    expect(w.emitted('undo')).toEqual([['s2']])
  })
})

// S1074 fix round 6 (RT6-3, V6-F3): a press on "Show it" while a cell is being edited keeps that edit first (the
// editor's press-outside rule), which changes the draft and so takes the refusal's words and the action away before
// the click lands; the press must still land on what was pressed, and the focus is never left on nothing (INV-33)
describe("[CAP-TXN-SAVE] [INV-33] the status line's action under a press (S1074 fix round 6)", () => {
  const REFUSED =
    'Not saved. 2026-03-31 Riverside Books: Beancount would not read this transaction. Change it and save again.'
  const later = () => new Promise((r) => setTimeout(r, 0))
  const actionButton = () =>
    [...document.body.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim() === 'Show it')
  const saveButton = () =>
    [...document.body.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
      b.textContent.trim().startsWith('Save 3'),
    )

  it('must not pass (RT6-3): the words the press itself took away take the pressed action with them', async () => {
    const runs: string[] = []
    const w = bar({
      status: REFUSED,
      statusTone: 'warning',
      action: { label: 'Show it', run: () => runs.push('show') },
    })
    actionButton()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    // the press outside the open cell kept its edit: the draft changed, the refusal's words went
    await w.setProps({ status: null, action: null })
    await flushPromises()
    const pressed = actionButton()
    expect(pressed).toBeDefined() // the line holds still while pressed
    expect(w.text()).toContain(REFUSED)
    pressed?.click()
    expect(runs).toEqual(['show'])
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await later()
    await flushPromises()
    expect(actionButton()).toBeUndefined() // the press over: the line as the page says it now
    expect(w.text()).not.toContain(REFUSED)
  })

  it('must not pass (V6-F3): the action taken away leaves the focus on nothing; the focus goes to Save', async () => {
    const w = bar({ status: REFUSED, statusTone: 'warning', action: { label: 'Show it', run: () => undefined } })
    actionButton()?.focus()
    expect(document.activeElement).toBe(actionButton())
    await w.setProps({ status: null, action: null }) // e.g. ⌘Z with the focus on "Show it"
    await flushPromises()
    expect(document.activeElement).toBe(saveButton())
  })

  it('a press that ends with the focus on nothing after its action went: the focus goes to Save', async () => {
    const w = bar({ status: REFUSED, statusTone: 'warning', action: { label: 'Show it', run: () => undefined } })
    actionButton()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await w.setProps({ status: null, action: null })
    actionButton()?.click()
    ;(document.activeElement as HTMLElement | null)?.blur() // the press took the focus off the closed editor
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await later()
    await flushPromises()
    expect(document.activeElement).toBe(saveButton())
  })

  it('must not pass: a focus something else took as the action went (a dialog the same change opened) goes to Save', async () => {
    const elsewhere = document.createElement('input')
    document.body.append(elsewhere)
    const w = bar({ status: REFUSED, statusTone: 'warning', action: { label: 'Show it', run: () => undefined } })
    actionButton()?.focus()
    await w.setProps({ status: null, action: null }) // the bar's change is drawn; the focus move waits a tick
    elsewhere.focus()
    await flushPromises()
    expect(document.activeElement).toBe(elsewhere)
  })

  it('must not pass: a press whose action stays (the row not found, the draft unchanged) moves the focus to Save', async () => {
    const w = bar({ status: REFUSED, statusTone: 'warning', action: { label: 'Show it', run: () => undefined } })
    actionButton()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    actionButton()?.click()
    ;(document.activeElement as HTMLElement | null)?.blur() // WebKit gives a pressed button no focus
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await later()
    await flushPromises()
    expect(actionButton()).toBeDefined()
    expect(document.activeElement).not.toBe(saveButton())
    expect(w.text()).toContain(REFUSED)
  })

  it('must not pass: the action that moved the focus (the refused row) loses it to Save when the words go', async () => {
    const elsewhere = document.createElement('input')
    document.body.append(elsewhere)
    const w = bar({
      status: REFUSED,
      statusTone: 'warning',
      action: {
        label: 'Show it',
        run: () => {
          elsewhere.focus()
        },
      },
    })
    actionButton()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    actionButton()?.focus()
    await w.setProps({ status: null, action: null })
    actionButton()?.click()
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await later()
    await flushPromises()
    expect(document.activeElement).toBe(elsewhere)
  })
})

describe('[CAP-TXN-SAVE] the sidebar dot’s port (J-D2)', () => {
  it('unknown until said, then per workspace', () => {
    expect(draftDotOf('ws-dot')).toBeUndefined()
    setDraftDot('ws-dot', true)
    setDraftDot('ws-other', false)
    expect(draftDotOf('ws-dot')).toBe(true)
    expect(draftDotOf('ws-other')).toBe(false)
  })
})
