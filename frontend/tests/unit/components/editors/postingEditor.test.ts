// [INV-33] [INV-15] [CAP-TXN-INLINE-EDIT] [CAP-TXN-KEYBOARD] The posting editor in a cell-mode DataTable (S1058,
// A-transactions TS16; Part A "Amount with cost or price": "Enter or ⌘E opens the posting editor"; Δ15 / Q4; R2-T12;
// board 3's C), over the gallery's investment transactions (`makeBlocks(n, true)`: #1 sells 10 VTI {210.00 USD,
// 2024-01-03} @@ 2,300.00 USD, #2 buys 5 VTI {{1,050.00 USD}}, #3 pays 100.00 EUR @ 1.08 USD, #4 sells from two lots),
// the real API layer and QueryClient over the invented list server (its commodities). A kept edit reaches the page
// through `onCommit` with the step's shape; nothing else is sent.
// Must not pass: a units edit that sends the @@ total; Esc keeping anything; a split line opened as if its units were
// known; a refused price kept.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'

import { createApi, installApi } from '../../../../src/api/client'
import { createErrorSink } from '../../../../src/app/errors'
import { createListServer } from '../../../../src/app/gallery/listServer'
import { CELL_COLUMNS, HARNESS_WORKSPACE, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import { PRICE_NEEDS } from '../../../../src/components/app/editors/postingForm'
import { provideToday } from '../../../../src/components/app/filters/today'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import type { CellEdit } from '../../../../src/components/app/table/types'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'

// happy-dom lays nothing out: the scroll region 600 px high, a block 44 px a line, a list 300 by 384 px
const sizes = ['clientHeight', 'clientWidth', 'offsetHeight', 'offsetWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const size = (el: HTMLElement, p: (typeof sizes)[number]): number => {
    const r = el.getAttribute('role')
    if (r === 'listbox') return p.endsWith('Height') ? 300 : 384
    if (r === 'region') return p.endsWith('Height') ? 600 : 1000
    if (p === 'offsetHeight' && el.tagName === 'TBODY') return el.querySelectorAll('tr').length * 44
    if (p === 'offsetHeight' && el.tagName === 'THEAD') return 40
    return 0
  }
  for (const p of sizes)
    Object.defineProperty(HTMLElement.prototype, p, {
      configurable: true,
      get(this: HTMLElement) {
        return size(this, p)
      },
    })
})
afterAll(() => {
  sizes.forEach((p, i) => {
    const d = saved[i]
    if (d) Object.defineProperty(HTMLElement.prototype, p, d)
  })
})

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

// the visible columns (0: the checkbox): #, Date, Payee, Narration, Account, Amount, Currency
const PAYEE = 3
const AMOUNT = 6
const TODAY = parseCivilDate('2026-12-29') as CivilDate

/** The server's check of a kept edit (S1074): each call recorded with its change, answered when the test says. */
function checker() {
  const calls: { change: unknown; answer: (refused: string | null) => void }[] = []
  const check = (_b: unknown, _lines: unknown, _line: number, change: unknown): Promise<string | null> =>
    new Promise((resolve) => calls.push({ change, answer: resolve }))
  return { calls, check }
}

function setup(check?: ReturnType<typeof checker>['check']) {
  const server = createListServer({ count: 0, delay: 0, accounts: 0 })
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const commits: CellEdit[] = []
  const Host = defineComponent({
    setup() {
      provideClipboard(() => Promise.resolve(true))
      provideTablePort({ apple: true })
      return () =>
        h(TooltipProvider, null, () =>
          h(DataTable as never, {
            label: 'Transactions',
            columns:
              check === undefined
                ? CELL_COLUMNS
                : CELL_COLUMNS.map((c) =>
                    c.editor?.kind === 'posting' ? { ...c, editor: { ...c.editor, check } } : c,
                  ),
            blocks: makeBlocks(2, true),
            total: 7,
            noun: { one: 'transaction', other: 'transactions' },
            readKey: 'r1',
            selectable: true,
            gridLines: 'ledger',
            mode: 'cell',
            onCommit: (c: CellEdit) => commits.push(c),
          }),
        )
    },
  })
  const w = mount(Host, {
    attachTo: document.body,
    global: {
      plugins: [
        (app) => {
          installQueryClient(app, client)
          installApi(app, api)
          provideToday(app, () => TODAY)
        },
      ],
    },
  })
  mounted.push(w)
  return { commits, w }
}

const settle = async () => {
  await flushPromises()
  for (let i = 0; i < 4; i++) await nextTick()
  await new Promise((r) => setTimeout(r, 0))
  await flushPromises()
}
const bodyOf = (id: string) =>
  [...document.querySelectorAll('tbody')].find((b) => b.id.endsWith(`-b-${id}`)) as HTMLElement
const cellOf = (id: string, line: number, col: number) =>
  bodyOf(id).querySelector(
    `tr:nth-of-type(${String(line + 1)}) > td[aria-colindex="${String(col + 1)}"]`,
  ) as HTMLElement
function key(target: Element | null, k: string, init: KeyboardEventInit = {}): KeyboardEvent {
  const e = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init })
  target?.dispatchEvent(e)
  return e
}
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
const field = (name: string) =>
  [...(dialog()?.querySelectorAll<HTMLInputElement>('input') ?? [])].find(
    (i) =>
      (i.getAttribute('aria-labelledby') ?? '')
        .split(' ')
        .map((id) => document.getElementById(id)?.textContent.trim() ?? '')
        .join(' ') === name,
  ) ?? null
function type(el: HTMLInputElement | null, text: string): void {
  if (el === null) throw new TypeError('no field')
  el.value = text
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
const text = () => dialog()?.textContent.replace(/\s+/g, ' ') ?? ''
const alert = () => dialog()?.querySelector('[role="alert"]')?.textContent.trim() ?? null
const button = (name: string) =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find((b) =>
    (b.getAttribute('aria-label') ?? b.textContent.trim()).startsWith(name),
  ) ?? null
const radio = (name: string) =>
  [...(dialog()?.querySelectorAll<HTMLInputElement>('input[type="radio"]') ?? [])].find(
    (r) => r.labels?.[0]?.textContent.trim() === name,
  ) ?? null
const outside = () => document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
const where = () => {
  const el = document.activeElement
  const body = el?.closest('tbody')
  const tr = el?.closest('tr')
  if (!(el instanceof HTMLTableCellElement) || body == null || tr == null) return null
  return {
    id: body.id.replace(/^.*-b-/, ''),
    line: [...body.querySelectorAll('tr')].indexOf(tr),
    col: Number(el.getAttribute('aria-colindex')) - 1,
  }
}
async function open(id: string, line: number, col: number, start: KeyboardEventInit = { key: 'Enter' }) {
  cellOf(id, line, col).focus()
  await settle()
  key(document.activeElement, start.key ?? 'Enter', start)
  await settle()
}

describe('opening the posting editor', () => {
  it("Enter on the sale's Amount: board 3's posting, the units selected, the per-unit price under @@", async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT)
    expect(dialog()?.getAttribute('aria-labelledby')).not.toBeNull()
    expect(text()).toContain('Posting: Assets:Broker:VTI')
    const units = field('Units')
    expect(document.activeElement).toBe(units)
    expect(units?.value).toBe('−10')
    expect(text()).toContain('Reads as: −10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    expect(text()).toContain('≈ 230.00 USD each (not written)')
    expect(field('Cost Per unit')?.value).toBe('210.00')
    expect(field('Cost Date')?.value).toBe('2024-01-03')
    expect(field('Price Total')?.value).toBe('2,300.00')
  })
  it('⌘E from any cell of the line opens it there', async () => {
    setup()
    await settle()
    await open('v0', 0, PAYEE, { key: 'e', metaKey: true })
    expect(text()).toContain('Posting: Assets:Broker:VTI')
    expect(where()).toBeNull() // focus is in the editor
  })
  it('a typed digit starts the units with it, as typing into a cell does', async () => {
    setup()
    await settle()
    await open('v0', 1, AMOUNT, { key: '7' })
    expect(text()).toContain('Posting: Assets:Broker:Cash')
    expect(field('Units')?.value).toBe('7')
  })
})

describe('Q4: the total stays; the per-unit price follows the units as typed (R2-T12)', () => {
  it('units −10 → −5: "≈ 460.00 USD each", and Enter keeps the units only', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    await settle()
    expect(text()).toContain('≈ 460.00 USD each (not written)')
    key(field('Units'), 'Enter')
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toHaveLength(1)
    expect(commits[0]?.posting).toEqual({ kind: 'posting', source_index: 0, set: { units: '-5' }, clear: [] })
    expect(commits[0]?.value).toBe('−5 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    expect(where()).toEqual({ id: 'v0', line: 1, col: AMOUNT })
  })
  it('RF-4: under a cost total the units edit keeps the total, and the per-unit cost follows', async () => {
    const { commits } = setup()
    await settle()
    await open('v1', 0, AMOUNT)
    expect(text()).toContain('≈ 210.00 USD each (not written)')
    type(field('Units'), '10')
    await settle()
    expect(text()).toContain('≈ 105.00 USD each (not written)')
    key(field('Units'), 'Enter')
    await settle()
    expect(commits[0]?.posting).toEqual({ kind: 'posting', source_index: 0, set: { units: '10' }, clear: [] })
  })
  it("a cost correction sends the whole cost with the cost's date", async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Cost Per unit'), '205.00')
    key(field('Cost Per unit'), 'Enter')
    await settle()
    expect(commits[0]?.posting).toEqual({
      kind: 'posting',
      source_index: 0,
      set: { cost: { form: '{}', per: '205.00', total: null, currency: 'USD', date: '2024-01-03', label: null } },
      clear: [],
    })
  })
})

describe('ending', () => {
  it('must not pass: Esc keeps nothing, and focus returns to the cell', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Escape')
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toEqual([])
    expect(where()).toEqual({ id: 'v0', line: 0, col: AMOUNT })
  })
  it('an unchanged posting kept by Enter sends nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    key(field('Units'), 'Enter')
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toEqual([])
  })
  it('None on the price, then Enter on the choice: the price is cleared', async () => {
    const { commits } = setup()
    await settle()
    await open('v2', 0, AMOUNT)
    const none = [...(dialog()?.querySelectorAll<HTMLInputElement>('input[type="radio"]') ?? [])].filter(
      (r) => r.value === 'none',
    )[1]
    none?.click()
    await settle()
    key(none ?? null, 'Enter')
    await settle()
    expect(commits[0]?.posting).toEqual({ kind: 'posting', source_index: 0, set: {}, clear: ['price'] })
  })
  it('must not pass: a price with no amount stays open with its reason, and keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('v2', 0, AMOUNT)
    type(field('Price Per unit'), '')
    key(field('Price Per unit'), 'Enter')
    await settle()
    expect(dialog()?.querySelector('[role="alert"]')?.textContent.trim()).toBe(PRICE_NEEDS)
    expect(commits).toEqual([])
    key(field('Units'), 'Escape')
    await settle()
    expect(commits).toEqual([])
  })
  it('must not pass: text that is not an amount is marked; Enter keeps nothing; a press outside keeps nothing and the editor stays', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '1,5')
    key(field('Units'), 'Enter')
    await settle()
    expect(field('Units')?.getAttribute('aria-invalid')).toBe('true')
    expect(alert()).toBe('Correct the marked field first.')
    expect(commits).toEqual([])
    outside()
    await settle()
    expect(dialog()).not.toBeNull()
    expect(commits).toEqual([])
    expect(document.activeElement).toBe(field('Units'))
  })
  it('must not pass: a press outside with a refused part keeps nothing; the editor stays with the reason', async () => {
    const { commits } = setup()
    await settle()
    await open('v2', 0, AMOUNT)
    type(field('Price Per unit'), '')
    outside()
    await settle()
    expect(dialog()).not.toBeNull()
    expect(alert()).toBe(PRICE_NEEDS)
    expect(commits).toEqual([])
  })
  it('a press outside the editor keeps the change', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await settle()
    expect(dialog()).toBeNull()
    expect(commits[0]?.posting?.set).toEqual({ units: '-5' })
  })
  it('Tab from Done goes back to Units: focus stays in the editor', async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT)
    const done = [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.trim().startsWith('Done'))
    done?.focus()
    key(done ?? null, 'Tab')
    await settle()
    expect(document.activeElement).toBe(field('Units'))
    key(field('Units'), 'Tab', { shiftKey: true })
    await settle()
    expect(document.activeElement).toBe(done)
  })
})

describe('must not pass: a line whose written units are not stated is not opened as if they were', () => {
  it('a sale booked as two lots says so, with Close', async () => {
    const { commits } = setup()
    await settle()
    await open('v3', 0, AMOUNT)
    expect(dialog()?.querySelector('[role="alert"]')?.textContent).toBe(
      'This line was read as 2 rows, so its amount as written is not known here. Change it in the ledger file.',
    )
    expect(field('Units')).toBeNull()
    key(document.activeElement, 'Escape')
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toEqual([])
  })
})

// --- fix round 1 (verifier round 1, head da3ad30e) ---------------------------------------------------------------------

describe('V1, V2: a kept edit reads every box whole, as the box would', () => {
  it('V1: 1,5 typed key by key, then a press outside: nothing kept (never the prefix 1)', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '1')
    type(field('Units'), '1,')
    type(field('Units'), '1,5')
    await settle()
    outside()
    await settle()
    expect(commits).toEqual([])
    expect(dialog()).not.toBeNull()
    expect(field('Units')?.getAttribute('aria-invalid')).toBe('true')
  })
  it('V1: a price total 23 then 23x, then a press outside: nothing kept (never @@ 23)', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Price Total'), '23')
    type(field('Price Total'), '23x')
    outside()
    await settle()
    expect(commits).toEqual([])
    expect(field('Price Total')?.getAttribute('aria-invalid')).toBe('true')
  })
  it('V1: the same text with Done: nothing kept, the box marked', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Price Total'), '23x')
    button('Done')?.click()
    await settle()
    expect(commits).toEqual([])
    expect(alert()).toBe('Correct the marked field first.')
  })
  it('V2: a cost date typed, then a press outside: the date is kept', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    type(field('Cost Date'), '2024-01-05')
    outside()
    await settle()
    expect(commits[0]?.posting?.set).toEqual({
      units: '-5',
      cost: { form: '{}', per: '210.00', total: null, currency: 'USD', date: '2024-01-05', label: null },
    })
  })
  it('must not pass: a date that is no date, then a press outside: nothing kept', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Cost Date'), '2024-13-05')
    outside()
    await settle()
    expect(commits).toEqual([])
    expect(field('Cost Date')?.getAttribute('aria-invalid')).toBe('true')
  })
})

describe('S1074 (BL-1178, OQ-1 C): a kept edit asks the server, which alone refuses', () => {
  it('Enter: "Checking…", then the server\'s refusal keeps the editor open with its words; nothing kept', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '0')
    key(field('Units'), 'Enter')
    await settle()
    expect(text()).toContain('Checking…')
    expect(calls).toHaveLength(1)
    expect(calls[0]?.change).toMatchObject({ kind: 'posting', source_index: 0, set: { units: '0' } })
    calls[0]?.answer('Beancount would not read this as the change asked for.')
    await settle()
    expect(commits).toEqual([])
    expect(dialog()).not.toBeNull()
    expect(alert()).toBe('Beancount would not read this as the change asked for.')
    expect(text()).not.toContain('Checking…')
  })
  it('must not pass: Enter keeps before the server answers; the answer null keeps the change', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Enter')
    await settle()
    expect(commits).toEqual([])
    calls[0]?.answer(null)
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ units: '-5' })
    expect(dialog()).toBeNull()
  })
  it('Done asks the server too', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    button('Done')?.click()
    await settle()
    expect(calls).toHaveLength(1)
    calls[0]?.answer('A refusal.')
    await settle()
    expect(commits).toEqual([])
    expect(alert()).toBe('A refusal.')
  })
  it('a press outside asks the server; its refusal brings focus back into the editor', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '0')
    outside()
    await settle()
    expect(calls).toHaveLength(1)
    ;(document.activeElement as HTMLElement | null)?.blur()
    calls[0]?.answer('A refusal.')
    await settle()
    expect(commits).toEqual([])
    expect(dialog()?.contains(document.activeElement)).toBe(true)
  })
  it('a second Enter while the server checks sends no second check', async () => {
    const { calls, check } = checker()
    setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Enter')
    await settle()
    key(field('Units'), 'Enter')
    button('Done')?.click()
    await settle()
    expect(calls).toHaveLength(1)
  })
  it('Esc while the server checks: the answer, when it comes, keeps nothing', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Enter')
    await settle()
    key(field('Units'), 'Escape')
    await settle()
    expect(dialog()).toBeNull()
    calls[0]?.answer(null)
    await settle()
    expect(commits).toEqual([])
  })
  it('must not pass: an edit typed while the server checks is lost to the earlier answer', async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Enter')
    await settle()
    type(field('Units'), '-6')
    calls[0]?.answer(null)
    await settle()
    expect(commits).toEqual([])
    expect(dialog()).not.toBeNull()
    key(field('Units'), 'Enter')
    await settle()
    expect(calls[1]?.change).toMatchObject({ set: { units: '-6' } })
    calls[1]?.answer(null)
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ units: '-6' })
  })
  it('an editor gone while the server checks (the table drawn anew): the answer keeps nothing', async () => {
    const { calls, check } = checker()
    const { commits, w } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'Enter')
    await settle()
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    calls[0]?.answer(null)
    await settle()
    expect(commits).toEqual([])
  })
  it("⌘F keeps the edit after the server's answer, then leaves the editor (fix round 1, RT1-4; R2-D1)", async () => {
    const { calls, check } = checker()
    const { commits } = setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    key(field('Units'), 'f', { metaKey: true })
    await settle()
    expect(calls).toHaveLength(1)
    expect(commits).toEqual([])
    calls[0]?.answer(null)
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ units: '-5' })
    expect(dialog()).toBeNull()
  })
  it('an unchanged posting asks nothing', async () => {
    const { calls, check } = checker()
    setup(check)
    await settle()
    await open('v0', 0, AMOUNT)
    key(field('Units'), 'Enter')
    await settle()
    expect(calls).toEqual([])
    expect(dialog()).toBeNull()
  })
})

describe('a switch of form clears the number (owner, 2026-12-29: "Clear the number (Rec.)")', () => {
  it('Total @@ → Per unit @ empties the number; Enter then refuses, nothing kept', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    radio('Per unit @')?.click()
    await settle()
    expect(field('Price Per unit')?.value).toBe('')
    expect(text()).not.toContain('@ 2,300.00')
    key(radio('Per unit @'), 'Enter')
    await settle()
    expect(alert()).toBe(PRICE_NEEDS)
    expect(commits).toEqual([])
  })
  it('a typed figure in the new form is kept', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    radio('Per unit @')?.click()
    await settle()
    type(field('Price Per unit'), '230.00')
    key(field('Price Per unit'), 'Enter')
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ price: { form: '@', number: '230.00', currency: 'USD' } })
  })
})

describe('F3: every way in', () => {
  it('F2 opens it with the units selected', async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT, { key: 'F2' })
    expect(document.activeElement).toBe(field('Units'))
    expect(field('Units')?.value).toBe('−10')
  })
  it('a double click opens it', async () => {
    setup()
    await settle()
    const cell = cellOf('v0', 0, AMOUNT)
    cell.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    cell.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    cell.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    cell.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    await settle()
    expect(text()).toContain('Posting: Assets:Broker:VTI')
  })
  it('⌫ opens it with Units empty (R2-D27)', async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT, { key: 'Backspace' })
    expect(field('Units')?.value).toBe('')
    expect(text()).toContain('Reads as: VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
  })
  it('a pasted grouped amount is read as the box reads it', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 1, AMOUNT)
    const units = field('Units')
    units?.dispatchEvent(new Event('paste', { bubbles: true }))
    type(units, '2,345.50')
    key(units, 'Enter')
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ units: '2345.50' })
  })
  it('another window taking focus leaves the editor open', async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    field('Units')?.dispatchEvent(new FocusEvent('blur'))
    window.dispatchEvent(new Event('blur'))
    await settle()
    expect(dialog()).not.toBeNull()
    expect(field('Units')?.value).toBe('-5')
  })
})

describe('F3: the commodity list inside the editor', () => {
  const list = () => document.querySelector('[role="listbox"]')
  const combo = () => document.querySelector<HTMLInputElement>('[role="dialog"] input[role="combobox"]')
  it('Enter opens the list; typing and Enter pick: the list closes, the editor stays, the commodity changes', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 1, AMOUNT)
    const commodity = button('Commodity: USD')
    commodity?.focus()
    commodity?.click()
    await settle()
    expect(list()).not.toBeNull()
    type(combo(), 'EU')
    await settle()
    key(combo(), 'Enter')
    await settle()
    expect(list()).toBeNull()
    expect(dialog()).not.toBeNull()
    expect(document.activeElement).toBe(button('Commodity: EUR'))
    expect(commits).toEqual([])
    key(field('Units'), 'Enter')
    await settle()
    expect(commits[0]?.posting?.set).toEqual({ commodity: 'EUR' })
  })
  it('Esc closes only the list: the editor stays, the commodity is unchanged', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 1, AMOUNT)
    button('Commodity: USD')?.click()
    await settle()
    type(combo(), 'EU')
    key(combo(), 'Escape')
    await settle()
    expect(list()).toBeNull()
    expect(dialog()).not.toBeNull()
    expect(button('Commodity: USD')).not.toBeNull()
    expect(document.activeElement).toBe(button('Commodity: USD'))
    expect(commits).toEqual([])
  })
  it('Tab in the list keeps the pick and goes to the next field', async () => {
    setup()
    await settle()
    await open('v0', 1, AMOUNT)
    button('Commodity: USD')?.click()
    await settle()
    type(combo(), 'EU')
    await settle()
    key(combo(), 'Tab')
    await settle()
    expect(list()).toBeNull()
    expect(button('Commodity: EUR')).not.toBeNull()
    expect((document.activeElement as HTMLInputElement | null)?.type).toBe('radio')
  })
})

// --- fix round 2 (verifier round 2, head 9a5df53c; the owner's options note: "Guard + fix the Lows (Rec.)") ----------

describe('A13, A14: while the editor is open, a press on the grid starts nothing and moves nothing', () => {
  it('A13: a double click on another Amount cell with a box refused: the open edit stays, never replaced', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '1,5')
    type(field('Price Total'), '2400.00')
    await settle()
    const other = cellOf('v1', 0, AMOUNT)
    for (const detail of [1, 2]) {
      other.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
      other.dispatchEvent(new MouseEvent('click', { bubbles: true, detail }))
      await settle()
    }
    expect(document.querySelectorAll('[role="dialog"]')).toHaveLength(1)
    expect(text()).toContain('Posting: Assets:Broker:VTI')
    expect(field('Price Total')?.value).toBe('2400.00')
    expect(field('Units')?.getAttribute('aria-invalid')).toBe('true')
    expect(commits).toEqual([])
  })
  it('A14: a press on another block does not move the active cell: Enter then moves down from the edited line', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '1,5')
    await settle()
    cellOf('v2', 0, PAYEE).dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    cellOf('v2', 0, PAYEE).dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    await settle()
    const units = field('Units')
    expect(document.activeElement).toBe(units)
    type(units, '-5')
    key(units, 'Enter')
    await settle()
    expect(commits.map((c) => c.blockId)).toEqual(['v0'])
    expect(where()).toEqual({ id: 'v0', line: 1, col: AMOUNT })
  })
  it('a press on the grid after the editor ended (kept by the press) acts as usual', async () => {
    setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '-5')
    const other = cellOf('v2', 0, PAYEE)
    other.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    await settle()
    expect(dialog()).toBeNull()
    other.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    await settle()
    expect(where()).toEqual({ id: 'v2', line: 0, col: PAYEE })
  })
})

describe('M2: a refused "# total" text is forgotten when the cost changes form', () => {
  it('{502.12 # 9.95}: 9.9x typed, then Total {{}} and a figure: kept, the refused text gone with its box', async () => {
    const { commits } = setup()
    await settle()
    await open('v4', 0, AMOUNT)
    type(field('Cost Plus in total'), '9.9x')
    radio('Total {{}}')?.click()
    await settle()
    expect(field('Cost Plus in total')).toBeNull()
    type(field('Cost Total'), '5031.15')
    key(field('Cost Total'), 'Enter')
    await settle()
    expect(commits[0]?.posting?.set).toEqual({
      cost: { form: '{{}}', per: null, total: '5031.15', currency: 'USD', date: null, label: null },
    })
  })
})

describe('A8: the Label box compared with what was written', () => {
  it('a label left as written, after typing and deleting, sends nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    const label = field('Cost Label')
    type(label, 'x')
    type(label, '')
    key(field('Units'), 'Enter')
    await settle()
    expect(commits).toEqual([])
  })
})
