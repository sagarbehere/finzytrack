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

function setup() {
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
            columns: CELL_COLUMNS,
            blocks: makeBlocks(2, true),
            total: 6,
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
  return { commits }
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
    (i) => document.getElementById(i.getAttribute('aria-labelledby') ?? '')?.textContent.trim() === name,
  ) ?? null
function type(el: HTMLInputElement | null, text: string): void {
  if (el === null) throw new TypeError('no field')
  el.value = text
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
const text = () => dialog()?.textContent.replace(/\s+/g, ' ') ?? ''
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
    expect(field('Per unit')?.value).toBe('210.00')
    expect(field('Date')?.value).toBe('2024-01-03')
    expect(field('Total')?.value).toBe('2,300.00')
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
    type(field('Per unit'), '205.00')
    key(field('Per unit'), 'Enter')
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
    type(field('Per unit'), '')
    key(field('Per unit'), 'Enter')
    await settle()
    expect(dialog()?.querySelector('[role="alert"]')?.textContent.trim()).toBe(PRICE_NEEDS)
    expect(commits).toEqual([])
    key(field('Units'), 'Escape')
    await settle()
    expect(commits).toEqual([])
  })
  it('must not pass: text that is not an amount is marked; Enter keeps nothing; a press outside then keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('v0', 0, AMOUNT)
    type(field('Units'), '1,5')
    key(field('Units'), 'Enter')
    await settle()
    expect(field('Units')?.getAttribute('aria-invalid')).toBe('true')
    expect(dialog()?.querySelector('[role="alert"]')?.textContent.trim()).toBe('Correct the marked field first.')
    expect(commits).toEqual([])
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toEqual([])
  })
  it('must not pass: a press outside with a refused part keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('v2', 0, AMOUNT)
    type(field('Per unit'), '')
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await settle()
    expect(dialog()).toBeNull()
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
      'This line was booked as 2 lots, so its amount as written is not known here. Change it in the ledger file.',
    )
    expect(field('Units')).toBeNull()
    key(document.activeElement, 'Escape')
    await settle()
    expect(dialog()).toBeNull()
    expect(commits).toEqual([])
  })
})
