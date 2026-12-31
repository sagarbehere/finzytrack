// [CAP-TXN-SAVE] [INV-33] The table's read-only cells (S1067, A-transactions TS19a, BL-1165; Δ5: "while a save runs or
// its outcome is unknown, its rows are read-only ('This row is being saved.'); other rows stay editable"): a cell
// whose row the page holds read-only opens no editor by any way in (a typed character, Enter, F2, ⌫, a double click)
// and says the page's words; a cell of any other row edits as before. Mounted in a cell-mode DataTable over the
// gallery's columns (invented data, INV-23). Must not pass: an editor opened on a locked row; an edit sent from it; a
// locked row's refusal stopping another row's edit.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'

import { createApi, installApi } from '../../../../src/api/client'
import { createErrorSink } from '../../../../src/app/errors'
import { createListServer } from '../../../../src/app/gallery/listServer'
import { CELL_COLUMNS, HARNESS_WORKSPACE, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'

const sizes = ['clientHeight', 'clientWidth', 'offsetHeight', 'offsetWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const size = (el: HTMLElement, p: (typeof sizes)[number]): number => {
    if (el.getAttribute('role') === 'region') return p.endsWith('Height') ? 600 : 1000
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
  dismissAllToasts()
})

const LOCKED = 'This row is being saved.'
const BLOCKS = makeBlocks(3)
const lockedId = BLOCKS[0]?.id ?? ''
const openId = BLOCKS[1]?.id ?? ''

function setup() {
  const server = createListServer({ count: 0, delay: 0, accounts: 0 })
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const commits: string[] = []
  const Host = defineComponent({
    setup() {
      provideClipboard(() => Promise.resolve(true))
      provideTablePort({ apple: true })
      return () =>
        h(TooltipProvider, null, () =>
          h(DataTable as never, {
            label: 'Transactions',
            columns: CELL_COLUMNS,
            blocks: BLOCKS,
            total: 3,
            noun: { one: 'transaction', other: 'transactions' },
            readKey: 'r1',
            mode: 'cell',
            onCommit: (c: { blockId: string }) => commits.push(c.blockId),
            readOnly: (b: { n: number }) => (b.n === BLOCKS[0]?.block.n ? LOCKED : null),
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
// the visible columns (0: no checkbox here): #, Date, Payee, Narration, Account, Amount, Currency
const PAYEE = 3
const cellOf = (id: string, col: number) =>
  bodyOf(id).querySelector(`tr:nth-of-type(1) > td[aria-colindex="${String(col)}"]`) as HTMLElement
function key(target: Element | null, k: string): void {
  target?.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }))
}
const editor = () => document.querySelector('table input, table textarea')
const said = () => toastEntries.value.map((t) => t.title)

describe('[CAP-TXN-SAVE] BL-1165: a row being saved takes no edit', () => {
  it.each([
    ['a typed character', 'x'],
    ['Enter', 'Enter'],
    ['F2', 'F2'],
    ['⌫', 'Backspace'],
  ])('must not pass: %s on a locked row’s cell opens an editor', async (_name, k) => {
    setup()
    await settle()
    const cell = cellOf(lockedId, PAYEE)
    cell.click()
    await settle()
    key(document.activeElement, k)
    await settle()
    expect(editor()).toBeNull()
    expect(said()).toContain(LOCKED)
  })
  it('must not pass: a double click on a locked row’s cell opens an editor', async () => {
    setup()
    await settle()
    const cell = cellOf(lockedId, PAYEE)
    cell.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    cell.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    await settle()
    expect(editor()).toBeNull()
  })
  it('another row’s cell edits and keeps as before', async () => {
    const { commits } = setup()
    await settle()
    cellOf(openId, PAYEE).click()
    await settle()
    key(document.activeElement, 'Z')
    await settle()
    expect(editor()).not.toBeNull()
    key(editor(), 'Enter')
    await settle()
    expect(commits).toEqual([openId])
    expect(said()).not.toContain(LOCKED)
  })
})
