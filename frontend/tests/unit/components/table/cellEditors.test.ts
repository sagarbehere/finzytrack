// [INV-15] [INV-33] [CAP-TXN-INLINE-EDIT] [CAP-UI-PICKERS] The grid's typed cell editors (S1055, A-transactions TS15;
// Part A "Editing": Flag, Tags and links, Account with R2-D10, Currency; R2-D27; B.2.3 "Editors in cells"), mounted in
// a cell-mode DataTable over the gallery's columns (`CELL_COLUMNS`, Flag and "Tags and links" shown), the real API
// layer and QueryClient over the invented list server (its accounts and commodities). Each kept edit reaches the page
// as text through `onCommit`; nothing else is sent.
// Must not pass: a refused flag or word kept; typed text kept as an account or commodity; a pick that is not shown;
// an edit with typed text matching nothing ending; Esc keeping anything.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'

import { createApi, installApi } from '../../../../src/api/client'
import { createErrorSink } from '../../../../src/app/errors'
import { KEYS } from '../../../../src/components/app/keyActions'
import { createListServer, type ListServer } from '../../../../src/app/gallery/listServer'
import { CELL_COLUMNS, HARNESS_WORKSPACE, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import { NO_ACCOUNT_MATCHES } from '../../../../src/components/app/accounts/choices'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { CELL_TEXT_MAX, TOO_LONG } from '../../../../src/components/app/table/cellChoice'
import { FLAG_HELP } from '../../../../src/domain/flags'
import { START_WITH } from '../../../../src/domain/tagsLinks'

// happy-dom lays nothing out: the scroll region 600 px high, a block 44 px a line, a picker's list 300 by 384 px
const sizes = ['clientHeight', 'clientWidth', 'offsetHeight', 'offsetWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const role = (el: HTMLElement) => el.getAttribute('role')
  const size = (el: HTMLElement, p: (typeof sizes)[number]): number => {
    const r = role(el)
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

const COLUMNS = CELL_COLUMNS.map((c) => (c.id === 'flag' || c.id === 'tags' ? { ...c, hidden: false } : c))
// the visible columns (0: the checkbox): #, Date, Flag, Payee, Narration, Tags and links, Account, Amount, Currency
const FLAG = 3
const TAGS = 6
const ACCOUNT = 7
const CURRENCY = 9

interface Commit {
  blockId: string
  line: number | null
  columnId: string
  value: string
}

function setup(server: ListServer = createListServer({ count: 0, delay: 0, accounts: 0 })) {
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const commits: Commit[] = []
  const filtered: string[] = []
  /** Each save, with how many edits were kept before it. */
  const saves: number[] = []
  const Host = defineComponent({
    setup() {
      provideClipboard(() => Promise.resolve(true))
      provideTablePort({ apple: true })
      return () =>
        h(TooltipProvider, null, () =>
          h(DataTable as never, {
            label: 'Transactions',
            columns: COLUMNS,
            blocks: makeBlocks(6),
            total: 6,
            noun: { one: 'transaction', other: 'transactions' },
            readKey: 'r1',
            selectable: true,
            gridLines: 'ledger',
            mode: 'cell',
            focusFilter: () => filtered.push('filter'),
            onCommit: (c: Commit) => commits.push(c),
            onSave: () => saves.push(commits.length),
            saveActions: [KEYS.transactions.save, KEYS.review.confirm],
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
        },
      ],
    },
  })
  mounted.push(w)
  return { w, commits, filtered, saves, server, client }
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
const box = () => document.querySelector<HTMLInputElement>('table input')
function type(text: string): void {
  const el = box()
  if (el === null) throw new TypeError('no editor open')
  el.value = text
  el.dispatchEvent(new Event('input', { bubbles: true }))
}
const alertText = () => document.querySelector('[role="alert"]')?.textContent.trim() ?? null
const statusTexts = () => [...document.querySelectorAll('[role="status"]')].map((e) => e.textContent.trim())
/** The options' names (each option's name span carries the whole name as its title; marks and badges aside). */
const optionNames = () => [...document.querySelectorAll<HTMLElement>('[role="option"] span[title]')].map((o) => o.title)
const options = () => [...document.querySelectorAll<HTMLElement>('[role="option"]')].map((o) => o.textContent)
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
async function open(id: string, line: number, col: number, start: { key: string } = { key: 'Enter' }) {
  cellOf(id, line, col).focus()
  await settle()
  key(document.activeElement, start.key)
  await settle()
}

describe('Flag: one of Beancount’s flags (S.9)', () => {
  it('a typed `!` is kept; Enter moves down', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: '!' })
    expect(box()?.value).toBe('!')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'flag', value: '!' }])
    expect(where()).toEqual({ id: 't1', line: 0, col: FLAG })
  })
  it('must not pass: a lower-case letter or two characters are refused, kept in the box, and nothing is kept', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: 'a' })
    key(box(), 'Enter')
    await settle()
    expect(alertText()).toBe(FLAG_HELP)
    expect(box()?.value).toBe('a')
    expect(box()?.getAttribute('aria-invalid')).toBe('true')
    type('**')
    key(box(), 'Tab')
    await settle()
    expect(alertText()).toBe(FLAG_HELP)
    expect(commits).toEqual([])
    key(box(), 'Escape')
    await settle()
    expect(box()).toBeNull()
    expect(commits).toEqual([])
  })
})

describe('Tags and links: chips (4.5)', () => {
  it('Enter shows the chips and an empty box; `#trip ` makes a chip; Enter keeps them all', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    expect(box()?.value).toBe('')
    expect(box()?.getAttribute('aria-label')).toBe('Tags and links: #work ^exp-118')
    type('#trip ')
    await settle()
    expect(box()?.value).toBe('')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([{ blockId: 't1', line: null, columnId: 'tags', value: '#work ^exp-118 #trip' }])
  })
  it('must not pass: a word without # or ^ stays in the box with the reason, and Enter keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    type('lunch ')
    await settle()
    expect(alertText()).toBe(START_WITH)
    expect(box()?.value).toBe('lunch')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([])
    expect(box()).not.toBeNull()
  })
  it('⌫ in an empty box takes the last chip back as text', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    key(box(), 'Backspace')
    await settle()
    expect(box()?.value).toBe('^exp-118')
    type('')
    key(box(), 'Tab')
    await settle()
    expect(commits).toEqual([{ blockId: 't1', line: null, columnId: 'tags', value: '#work' }])
  })
  it('R2-D27: ⌫ on the closed cell clears it: Enter keeps no tags and no links', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS, { key: 'Backspace' })
    expect(box()?.getAttribute('aria-label')).toBe('Tags and links: none')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([{ blockId: 't1', line: null, columnId: 'tags', value: '' }])
  })
})

describe('Account: the accounts open on the row’s date, existing ones only (INV-15, R2-D10)', () => {
  it('typing filters and highlights the first match; ↓ then Enter keeps the option moved to', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 1, ACCOUNT, { key: 'f' })
    expect(box()?.getAttribute('role')).toBe('combobox')
    const shown = options()
    expect(shown.length).toBeGreaterThan(1)
    expect(shown.every((o) => o.toLowerCase().includes('f'))).toBe(true)
    expect(document.querySelector('[role="option"][aria-selected="true"]')?.textContent).toBe(shown[0])
    key(box(), 'ArrowDown')
    await settle()
    const second = document.querySelector('[role="option"][aria-selected="true"]')
    expect(second?.textContent).toBe(shown[1])
    expect(box()?.getAttribute('aria-activedescendant')).toBe(second?.id)
    const picked = optionNames()[1]
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: 1, columnId: 'account', value: picked }])
  })
  it('the footer names the date and the counts; each option carries its kind', async () => {
    setup()
    await settle()
    await open('t0', 0, ACCOUNT)
    const footer = document.getElementById(box()?.getAttribute('aria-describedby') ?? '')
    expect(footer?.textContent.trim()).toMatch(
      /^Accounts open on 2026-11-01 · (\d+) of \1 · new names are not made here$/,
    )
    expect(options().some((o) => o.includes('Expenses:Food:Groceries') && o.includes('Expenses'))).toBe(true)
  })
  it('Enter with nothing typed keeps the account as it was: nothing is sent', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT)
    expect(box()?.value).toBe('Expenses:Food:Groceries')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([])
    expect(where()).toEqual({ id: 't0', line: 1, col: ACCOUNT })
  })
  it('must not pass: text matching nothing says R2-D10’s words, Enter and Tab keep the editor open, Esc keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT, { key: 'z' })
    type('zzz')
    await settle()
    expect(statusTexts()).toContain(NO_ACCOUNT_MATCHES)
    key(box(), 'Enter')
    key(box(), 'Tab')
    await settle()
    expect(box()?.value).toBe('zzz')
    expect(commits).toEqual([])
    key(box(), 'Escape')
    await settle()
    expect(box()).toBeNull()
    expect(commits).toEqual([])
  })
  it('a press on an option keeps it, with focus back on the cell', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT, { key: 'b' })
    const option = [...document.querySelectorAll<HTMLElement>('[role="option"]')].find((o) =>
      o.textContent.includes('Expenses:Food:Bakery'),
    )
    option?.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }))
    option?.click()
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: 0, columnId: 'account', value: 'Expenses:Food:Bakery' }])
    expect(where()).toEqual({ id: 't0', line: 0, col: ACCOUNT })
  })
})

describe('Currency: existing commodities only', () => {
  it('R2-D27: ⌫ opens the whole list, empty; `us` highlights USD; Tab in the last column goes to the next line', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, CURRENCY, { key: 'Backspace' })
    expect(box()?.value).toBe('')
    expect(options()).toEqual(['EUR', 'GBP', 'INR', 'JPY', 'USD', 'VTI', 'ZEN-MULTIASSET-G'])
    type('us')
    await settle()
    expect(options()).toEqual(['USD'])
    key(box(), 'Tab')
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: 0, columnId: 'currency', value: 'USD' }])
    // R2-D39: the next posting line's first editable posting cell (Account)
    expect(where()).toEqual({ id: 't0', line: 1, col: ACCOUNT })
  })
  it('the read failing says so; the editor opened again reads again', async () => {
    const server = createListServer({ count: 0, delay: 0, accounts: 0 })
    server.failCommodities(1)
    setup(server)
    await settle()
    await open('t0', 0, CURRENCY)
    expect(alertText()).toContain('Could not read the commodities.')
    key(box(), 'Escape')
    await settle()
    await open('t0', 0, CURRENCY)
    expect(options()).toContain('EUR')
  })
})

describe('R2-T8 (S1066): ⌘S and ⌘↵ in an open cell keep its edit first, then save', () => {
  it('the edit is kept before the save; must not pass: a save that misses the open cell’s edit', async () => {
    const { commits, saves } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: '!' })
    key(box(), 's', { metaKey: true })
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'flag', value: '!' }])
    expect(saves).toEqual([1])
    await open('t0', 0, CURRENCY, { key: 'u' })
    type('usd')
    await settle()
    key(box(), 'Enter', { metaKey: true })
    await settle()
    expect(commits.at(-1)).toEqual({ blockId: 't0', line: 0, columnId: 'currency', value: 'USD' })
    expect(saves).toEqual([1, 2])
  })

  it('a value its editor refuses stops the save and keeps the cell open', async () => {
    const { commits, saves } = setup()
    await settle()
    await open('t0', 0, CURRENCY, { key: 'z' })
    type('zzz-not-a-commodity')
    await settle()
    key(box(), 's', { metaKey: true })
    await settle()
    expect(commits).toEqual([])
    expect(saves).toEqual([])
  })
})

describe('R2-D1: ⌘F in an open cell keeps the edit and goes to the filter bar', () => {
  it('in the text editor and in a picker', async () => {
    const { commits, filtered } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: '!' })
    key(box(), 'f', { metaKey: true })
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'flag', value: '!' }])
    expect(filtered).toEqual(['filter'])
    await open('t0', 0, CURRENCY, { key: 'u' })
    type('usd')
    await settle()
    key(box(), 'f', { metaKey: true })
    await settle()
    expect(commits.at(-1)).toEqual({ blockId: 't0', line: 0, columnId: 'currency', value: 'USD' })
    expect(filtered).toEqual(['filter', 'filter'])
  })
})

describe('the one cap on a typed editor’s text (IMP-0146)', () => {
  it('must not pass: a chip box over the cap is refused whole, nothing made or kept; at the cap it is read', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    type(`#${'a'.repeat(CELL_TEXT_MAX)} `)
    await settle()
    expect(alertText()).toBe(TOO_LONG)
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([])
    type(`#${'a'.repeat(CELL_TEXT_MAX - 2)} `)
    await settle()
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([
      { blockId: 't1', line: null, columnId: 'tags', value: `#work ^exp-118 #${'a'.repeat(CELL_TEXT_MAX - 2)}` },
    ])
  })
  it('must not pass: a picker search over the cap is not searched; it says so and keeps the editor open', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, CURRENCY, { key: 'u' })
    type('u'.repeat(CELL_TEXT_MAX + 1))
    await settle()
    expect(statusTexts()).toContain(TOO_LONG)
    expect(options()).toEqual([])
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([])
  })
})

// --- S1055 fix round 1 (verifier V1-V3 and the refetch question) -------------------------------------------------------

/** A press elsewhere: focus moves to another cell of the table. */
async function pressElsewhere(): Promise<void> {
  cellOf('t3', 0, 2).focus()
  await settle()
}
/** Another window takes focus: the box loses it while the document has none (the edit goes on). */
async function otherWindow(): Promise<void> {
  const spy = vi.spyOn(document, 'hasFocus').mockReturnValue(false)
  box()?.blur()
  await settle()
  spy.mockRestore()
}

describe('round 1, V1: text erased back to empty highlights nothing; Enter keeps the held value', () => {
  it('account: Enter, `b`, erased, Enter: nothing highlighted, nothing sent', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT)
    type('b')
    await settle()
    type('')
    await settle()
    expect(document.querySelector('[role="option"][aria-selected="true"]')).toBeNull()
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([])
  })
})

describe('round 1, V2: leaving a picker without a pick keeps the held value (a highlight is not a choice)', () => {
  it('must not pass: account, `b` typed (the first match highlighted), then a press elsewhere: nothing sent', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT, { key: 'b' })
    expect(document.querySelector('[role="option"][aria-selected="true"]')).not.toBeNull()
    await pressElsewhere()
    expect(box()).toBeNull()
    expect(commits).toEqual([])
  })
  it('must not pass: currency, ↓ moved to an option, then a press elsewhere: nothing sent', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, CURRENCY, { key: 'Backspace' })
    key(box(), 'ArrowDown')
    key(box(), 'ArrowDown')
    await settle()
    await pressElsewhere()
    expect(commits).toEqual([])
  })
  it('must not pass: ↓ moved to an option, then Esc: nothing sent', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, ACCOUNT)
    key(box(), 'ArrowDown')
    key(box(), 'Escape')
    await settle()
    expect(commits).toEqual([])
  })
  it('another window taking focus does not end a picker’s edit (account and currency)', async () => {
    const { commits } = setup()
    await settle()
    for (const col of [ACCOUNT, CURRENCY]) {
      await open('t0', 0, col, { key: 'u' })
      await otherWindow()
      expect(box(), String(col)).not.toBeNull()
      key(box(), 'Escape')
      await settle()
    }
    expect(commits).toEqual([])
  })
})

describe('round 1, V3: a press elsewhere and another window, for the flag and the chips', () => {
  it('flag: a press elsewhere keeps a flag Beancount reads', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: '!' })
    await pressElsewhere()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'flag', value: '!' }])
  })
  it('must not pass: flag: a press elsewhere with a refused flag keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: 'a' })
    await pressElsewhere()
    expect(box()).toBeNull()
    expect(commits).toEqual([])
  })
  it('chips: a press elsewhere keeps the chips made', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    type('#trip ')
    await settle()
    await pressElsewhere()
    expect(commits).toEqual([{ blockId: 't1', line: null, columnId: 'tags', value: '#work ^exp-118 #trip' }])
  })
  it('must not pass: chips: a press elsewhere with a refused word in the box keeps nothing', async () => {
    const { commits } = setup()
    await settle()
    await open('t1', 0, TAGS)
    type('#trip ')
    await settle()
    type('lunch')
    await settle()
    await pressElsewhere()
    expect(box()).toBeNull()
    expect(commits).toEqual([])
  })
  it('another window taking focus does not end the flag’s or the chips’ edit', async () => {
    const { commits } = setup()
    await settle()
    await open('t0', 0, FLAG, { key: '!' })
    await otherWindow()
    expect(box()?.value).toBe('!')
    key(box(), 'Escape')
    await settle()
    await open('t1', 0, TAGS)
    await otherWindow()
    expect(box()).not.toBeNull()
    key(box(), 'Escape')
    await settle()
    expect(commits).toEqual([])
  })
})

describe('round 1: the list read again while the picker is open keeps the highlight on its name', () => {
  it('a code added before the highlighted one does not move the highlight; Enter keeps the same code', async () => {
    const { commits, server, client } = setup()
    await settle()
    await open('t0', 0, CURRENCY, { key: 'u' })
    type('us')
    await settle()
    expect(document.querySelector('[role="option"][aria-selected="true"]')?.textContent).toBe('USD')
    server.addCommodity('AUSD')
    await client.invalidateQueries()
    await settle()
    expect(options()).toEqual(['AUSD', 'USD'])
    expect(document.querySelector('[role="option"][aria-selected="true"]')?.textContent).toBe('USD')
    key(box(), 'Enter')
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: 0, columnId: 'currency', value: 'USD' }])
  })
})
