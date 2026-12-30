// [INV-33] [L9-15] The DataTable in row mode, mounted (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.13): one
// `<tbody>` per block with the block's cells spanning its lines; one Tab stop; the active row kept by id across new
// data and, when its id is gone, moved to the neighbour row (S0224, below); the keys it uses marked handled and the
// shell's left alone; a selection cleared when the read changes (T2); ⌘C through the port, its toast exactly what was
// written (T3); a block mutated in place throws (O3); and P3: a key press redraws no other block.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref, type DefineComponent } from 'vue'

import { COLUMNS, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import { tableSettingsStore } from '../../../../src/app/shell/tableSettings'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import DataTableBlock from '../../../../src/components/app/table/DataTableBlock.vue'
import { createKeyRegistry, provideKeyGroups, type KeyRegistry } from '../../../../src/components/app/keyGroups'
import { RENDER_PROBE } from '../../../../src/components/app/table/probe'
import { provideClipboard, type CopyText } from '../../../../src/components/app/clipboard'
import { provideTablePort, type TablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseWorkspaceKey } from '../../../../src/domain/brands'
import { workspaceStorage } from '../../../../src/platform/storage'

// The port's injection key is private to its module; a test provides it the way the app does, from a host component.
// The block component is generic; the test reads two of its props.
const Block = DataTableBlock as unknown as DefineComponent<{ focused: boolean; entry: { id: string } }>

const NOUN = { one: 'transaction', other: 'transactions' }
/** The specimen's columns shown by default (S0225: Flag and Memo are hidden until shown in the column menu). */
const SHOWN = COLUMNS.filter((c) => c.hidden !== true).length

interface Mounted {
  wrapper: VueWrapper
  /** The table's props as mounted, for `setProps({ tableProps: { ...base, … } })`. */
  base: Record<string, unknown>
  copied: string[]
  renders: string[]
}

function mountTable(
  props: Record<string, unknown> = {},
  port: Partial<TablePort> & { copy?: CopyText } = {},
  registry: KeyRegistry | null = null,
  slots: Record<string, () => unknown> = {},
  errors: unknown[] | null = null,
): Mounted {
  const copied: string[] = []
  const renders: string[] = []
  const Host = defineComponent({
    props: { tableProps: { type: Object, required: true } },
    setup(hostProps) {
      if (registry !== null) provideKeyGroups(registry)
      const { copy, ...rest } = port
      provideClipboard(
        copy ??
          ((text) => {
            copied.push(text)
            return Promise.resolve(true)
          }),
      )
      provideTablePort({ apple: true, ...rest })
      // A generic component's props through `h`: the test passes them whole, as a page's template would.
      // the ⋯ button's tooltip needs the provider the shell gives
      return () => h(TooltipProvider, null, () => h(DataTable as never, hostProps.tableProps, slots))
    },
  })
  const base: Record<string, unknown> = {
    label: 'Transactions',
    columns: COLUMNS,
    blocks: makeBlocks(20),
    total: 20,
    noun: NOUN,
    readKey: 'r1',
    selectable: true,
    gridLines: 'ledger',
    ...props,
  }
  const wrapper = mount(Host, {
    attachTo: document.body,
    props: { tableProps: base },
    global: {
      provide: { [RENDER_PROBE as symbol]: (id: string) => renders.push(id) },
      ...(errors === null ? {} : { config: { errorHandler: (e: unknown) => void errors.push(e) } }),
    },
  })
  return { wrapper, base, copied, renders }
}

const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
}
const bodies = (w: VueWrapper) => w.findAll('tbody:not([aria-hidden])')
const tabStops = (w: VueWrapper) => w.findAll('[tabindex="0"]')
function key(target: Element, init: KeyboardEventInit): KeyboardEvent {
  const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(e)
  return e
}
const active = () => document.activeElement

// happy-dom lays nothing out, so the virtualizer would see a zero-high viewport and draw nothing: the scroll region is
// given 600 px and each block 44 px per line, as a browser at the comfortable density would measure them.
const sizes = ['clientHeight', 'clientWidth', 'offsetHeight'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const region = (el: HTMLElement) => el.getAttribute('role') === 'region'
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', {
    configurable: true,
    get(this: HTMLElement) {
      return region(this) ? 600 : 0
    },
  })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    get(this: HTMLElement) {
      return region(this) ? 1000 : 0
    },
  })
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
    configurable: true,
    get(this: HTMLElement) {
      return this.tagName === 'TBODY' ? this.querySelectorAll('tr').length * 44 : this.tagName === 'THEAD' ? 40 : 0
    },
  })
})
afterAll(() => {
  sizes.forEach((p, i) => {
    const d = saved[i]
    if (d) Object.defineProperty(HTMLElement.prototype, p, d)
  })
})

afterEach(() => {
  dismissAllToasts()
  document.body.innerHTML = ''
})

describe('blocks', () => {
  it('draws a <tbody> per block, the block’s cells spanning its lines, near the view only', async () => {
    const { wrapper } = mountTable()
    await settle()
    const drawn = bodies(wrapper)
    expect(drawn.length).toBeGreaterThan(0)
    expect(drawn.length).toBeLessThan(20)
    // the 4th specimen block (index 3) has three postings: its Date cell spans them
    const three = drawn.find((b) => b.findAll('tr').length === 3)
    expect(three).toBeDefined()
    const cells = three?.findAll('tr')[0]?.findAll('td') ?? []
    expect(cells.find((c) => c.text() === '2026-11-04')?.attributes('rowspan')).toBe('3')
    expect(wrapper.find('table').attributes('role')).toBe('grid')
    expect(wrapper.find('table').attributes('aria-rowcount')).toBe('-1')
    expect(wrapper.text()).toContain('Showing 20 of 20')
  })

  // S0310 (BL-0445): a page whose blocks are of two kinds counts one of them in "Showing X of Y <noun>" (the Activity
  // list counts changes, never its outside rows). Must not pass: every block counted, or the rows' total shown.
  it('"Showing X of Y" counts only the blocks the page counts, against its own total, with its noun', async () => {
    const counted = {
      counts: (b: { n: number }) => b.n % 4 !== 0,
      total: 300,
      noun: { one: 'change', other: 'changes' },
    }
    const { wrapper } = mountTable({ total: 400, counted })
    await settle()
    expect(wrapper.text()).toContain('Showing 15 of 300 changes')
    expect(wrapper.text()).not.toContain('Showing 20')
    const one = mountTable({ blocks: makeBlocks(1), total: 1, counted: { ...counted, total: 1 } })
    await settle()
    expect(one.wrapper.text()).toContain('Showing 1 of 1 change')
    const unknown = mountTable({ total: null, counted: { ...counted, total: null } })
    await settle()
    expect(unknown.wrapper.text()).toContain('Showing 15 changes')
  })
})

describe('one Tab stop, kept by id', () => {
  it('has exactly one Tab stop; ↓ moves it to the next block and focuses it', async () => {
    const { wrapper } = mountTable()
    await settle()
    expect(tabStops(wrapper)).toHaveLength(1)
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    const e = key(first, { key: 'ArrowDown' })
    expect(e.defaultPrevented).toBe(true)
    await settle()
    expect(tabStops(wrapper)).toHaveLength(1)
    expect(active()?.closest('tbody')?.textContent).toContain('2026-11-02')
  })

  it('new data with the same ids keeps the active row and its focus', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowDown' })
    await settle()
    const focused = active()
    await wrapper.setProps({
      tableProps: { ...base, blocks: makeBlocks(20) },
    })
    await settle()
    expect(active()).toBe(focused)
    expect(tabStops(wrapper)[0]?.element).toBe(focused)
  })

  it('a gone id moves the Tab stop to the neighbour and, with focus elsewhere, moves no focus (S0224)', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    const outside = document.createElement('button')
    document.body.append(outside)
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowDown' })
    await settle()
    outside.focus()
    await wrapper.setProps({
      tableProps: { ...base, blocks: makeBlocks(20).filter((b) => b.id !== 't1') },
    })
    await settle()
    expect(active()).toBe(outside)
    expect(tabStops(wrapper)).toHaveLength(1)
    // the block now at the old index (1): t2, dated 2026-11-03
    expect(tabStops(wrapper)[0]?.element.closest('tbody')?.textContent).toContain('2026-11-03')
  })
})

describe('keys: the table’s are handled, the shell’s pass on', () => {
  it('marks its own keys handled and leaves ⌘1, ⌘K, ?, ← → and an unused Esc alone', async () => {
    const { wrapper } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    for (const init of [{ key: 'ArrowDown' }, { key: 'End' }, { key: ' ' }, { key: 'Escape' }])
      expect(key(cell, init).defaultPrevented, init.key).toBe(true)
    await settle()
    const now = active() as HTMLElement
    for (const init of [
      { key: '1', metaKey: true },
      { key: 'k', metaKey: true },
      { key: '?', shiftKey: true },
      { key: 'ArrowLeft' },
      { key: 'Escape' },
    ])
      expect(key(now, init).defaultPrevented, init.key).toBe(false)
  })
})

describe('selection', () => {
  it('Space selects the active block, and a new read clears it with a polite line (must not pass, T2)', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: ' ' })
    await settle()
    expect(wrapper.find('tbody tr[aria-selected="true"]').exists()).toBe(true)
    await wrapper.setProps({ tableProps: { ...base, readKey: 'r2' } })
    await settle()
    expect(wrapper.find('tbody tr[aria-selected="true"]').exists()).toBe(false)
    expect(wrapper.find('[role="status"]').text()).toBe('Selection cleared: the filter changed.')
  })

  it('Shift+↓ extends from the anchor', async () => {
    const { wrapper } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: ' ' })
    key(cell, { key: 'ArrowDown', shiftKey: true })
    await settle()
    key(active() as HTMLElement, { key: 'ArrowDown', shiftKey: true })
    await settle()
    expect(wrapper.findAll('tbody').filter((b) => b.find('tr[aria-selected="true"]').exists())).toHaveLength(3)
  })
})

describe('⌘C', () => {
  it('copies the active block as TSV and says so', async () => {
    const { wrapper, copied } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: 'c', metaKey: true }).defaultPrevented).toBe(true)
    await settle()
    expect(copied).toHaveLength(1)
    expect(copied[0]?.split('\n')[0]).toBe('#\tDate\tPayee\tNarration\tAccount\tAmount\tCurrency')
    expect(copied[0]).toContain('\t-1.00\tEUR')
    expect(toastEntries.value[0]?.title).toBe('Copied 1 transaction.')
  })

  it('a refused copy says so and claims nothing', async () => {
    const { wrapper } = mountTable({}, { copy: () => Promise.resolve(false) })
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: 'c', metaKey: true })
    await settle()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['The system did not allow copying.'])
  })

  it('with nothing active, ⌘C is left to the browser', async () => {
    const { wrapper, copied } = mountTable()
    await settle()
    const table = wrapper.find('table').element
    expect(key(table, { key: 'c', metaKey: true }).defaultPrevented).toBe(false)
    expect(copied).toHaveLength(0)
  })
})

describe('the block input contract (O3)', () => {
  it('a block mutated in place throws in development and tests', async () => {
    const blocks = makeBlocks(3)
    mountTable({ blocks })
    await settle()
    const first = blocks[0]
    expect(() => {
      ;(first as { id: string }).id = 'x'
    }).toThrow(TypeError)
    expect(() => {
      ;(first?.block as { payee: string }).payee = 'x'
    }).toThrow(TypeError)
  })
  it('a posting mutated in place throws too (the freeze is deep; verifier V3)', async () => {
    const blocks = makeBlocks(3)
    mountTable({ blocks })
    await settle()
    const line = blocks[0]?.lines[0] as { account: string }
    expect(() => {
      line.account = 'Expenses:Changed'
    }).toThrow(TypeError)
  })
})

describe('ARIA (verifier V5)', () => {
  it('numbers rows over the loaded lines, columns over the visible ones, and spans a block cell', async () => {
    const { wrapper } = mountTable()
    await settle()
    expect(wrapper.find('table').attributes('aria-multiselectable')).toBe('true')
    expect(wrapper.find('thead tr').attributes('aria-rowindex')).toBe('1')
    const drawn = bodies(wrapper)
    // blocks 0-2 have two lines each, block 3 three: its rows are 8, 9, 10
    expect(drawn[0]?.findAll('tr').map((r) => r.attributes('aria-rowindex'))).toEqual(['2', '3'])
    expect(drawn[1]?.findAll('tr').map((r) => r.attributes('aria-rowindex'))).toEqual(['4', '5'])
    expect(drawn[3]?.findAll('tr').map((r) => r.attributes('aria-rowindex'))).toEqual(['8', '9', '10'])
    const first = drawn[3]?.findAll('tr')[0]?.findAll('td') ?? []
    expect(first.map((c) => c.attributes('aria-colindex'))).toEqual(['1', '2', '3', '4', '5', '6', '7', '8'])
    expect(first[2]?.attributes('aria-rowspan')).toBe('3')
    expect(
      drawn[3]
        ?.findAll('tr')[1]
        ?.findAll('td')
        .map((c) => c.attributes('aria-colindex')),
    ).toEqual(['6', '7', '8'])
    expect(wrapper.findAll('th').map((c) => c.attributes('aria-colindex'))).toEqual([
      '1',
      '2',
      '3',
      '4',
      '5',
      '6',
      '7',
      '8',
    ])
  })
})

describe('the focused row is marked across the whole row (owner, 2026-12-04: "Mark the whole row")', () => {
  // happy-dom drops the mark's `color-mix()` value, so here the block's `focused` state is checked; the drawn mark on
  // every cell is checked in real browsers (e2e/gallery/table.spec.ts).
  it('only the block holding focus is focused, and it is unmarked when focus leaves the table', async () => {
    const { wrapper } = mountTable()
    await settle()
    const focusedBlocks = () =>
      wrapper
        .findAllComponents(Block)
        .map((b) => b.props() as { focused: boolean; entry: { id: string } })
        .filter((p) => p.focused)
        .map((p) => p.entry.id)
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: 'ArrowDown' })
    await settle()
    expect(focusedBlocks()).toEqual(['t1'])
    const outside = document.createElement('button')
    document.body.append(outside)
    outside.focus()
    await settle()
    expect(focusedBlocks()).toEqual([])
  })
})

describe('P3: a key press redraws no other block', () => {
  it('↓ redraws only the block it leaves and the block it reaches; Space only the active block', async () => {
    const { wrapper, renders } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    renders.length = 0
    key(cell, { key: 'ArrowDown' })
    await settle()
    expect([...new Set(renders)].sort()).toEqual(['t0', 't1'])
    renders.length = 0
    key(active() as HTMLElement, { key: ' ' })
    await settle()
    expect([...new Set(renders)]).toEqual(['t1'])
  })
})

// --- S0233 -----------------------------------------------------------------------------------------------------

/** A query state as `useQueryState` gives it (only the parts the table reads). */
const stateOf = (kind: 'idle' | 'loading' | 'empty' | 'data', more: { slow?: boolean; updating?: boolean } = {}) => ({
  kind: ref(kind),
  slow: ref(more.slow ?? false),
  updating: ref(more.updating ?? false),
})

describe('S0233: the states inside the table (QueryState’s table mode)', () => {
  it('loading: the header kept, skeleton rows, a hidden "Loading transactions…", no "Showing"', async () => {
    const { wrapper } = mountTable({ blocks: [], total: null, state: stateOf('loading') })
    await settle()
    expect(wrapper.findAll('th').length).toBeGreaterThan(1)
    expect(wrapper.findAll('tbody[aria-hidden="true"] tr').length).toBe(5)
    expect(wrapper.find('[role="region"]').attributes('aria-busy')).toBe('true')
    expect(wrapper.text()).toContain('Loading transactions…')
    expect(wrapper.text()).not.toContain('Showing')
    expect(wrapper.text()).not.toContain('Still working…')
    expect(tabStops(wrapper)).toHaveLength(0)
  })
  it('a slow first read adds "Still working…"', async () => {
    const { wrapper } = mountTable({ blocks: [], total: null, state: stateOf('loading', { slow: true }) })
    await settle()
    expect(wrapper.text()).toContain('Still working…')
  })
  it('empty: the page’s empty message in one row across the columns', async () => {
    const { wrapper } = mountTable({ blocks: [], total: 0, selectable: false, state: stateOf('empty') }, {}, null, {
      empty: () => h('p', 'No transactions match these filters.'),
    })
    await settle()
    const cell = wrapper.find('tbody td[colspan]')
    expect(cell.attributes('colspan')).toBe(String(SHOWN))
    expect(cell.text()).toBe('No transactions match these filters.')
    expect(wrapper.text()).not.toContain('Showing')
  })
  it('reading again over the rows: the bar, the rows kept', async () => {
    const { wrapper } = mountTable({ state: stateOf('data', { updating: true }) })
    await settle()
    expect(wrapper.find('[role="progressbar"]').attributes('aria-label')).toBe('Updating the transactions')
    expect(bodies(wrapper).length).toBeGreaterThan(0)
    expect(wrapper.text()).toContain('Showing 20 of 20')
  })
})

describe('S0233: the ⋯ menu', () => {
  const items = (runs: string[]) => (b: { n: number }) => [
    { label: 'Details', keys: { key: 'o', alt: true }, run: () => runs.push(`details ${String(b.n)}`) },
    { label: 'Delete', run: () => runs.push(`delete ${String(b.n)}`) },
  ]
  const menu = () => document.querySelector('[role="menu"]')
  it('draws a ⋯ for each block, named for its row, in a zero-width last column no Tab reaches', async () => {
    const { wrapper } = mountTable({ rowMenu: items([]), rowLabel: (b: { payee: string }) => b.payee })
    await settle()
    const buttons = wrapper.findAll('button[aria-haspopup="menu"]')
    expect(buttons.length).toBe(bodies(wrapper).length)
    // S1046 (R2-D1): Shift+F10 opens the menu; `.` is no key since S1027
    expect(buttons[0]?.attributes('aria-label')).toBe('Actions for Market Hall (⇧F10)')
    expect(buttons[0]?.attributes('tabindex')).toBe('-1')
    expect(wrapper.findAll('th').at(-1)?.text()).toBe('Actions')
    expect(wrapper.find('table').attributes('aria-colcount')).toBe(String(SHOWN + 2))
    expect(tabStops(wrapper)).toHaveLength(1)
  })
  it('`.` opens the active row’s menu with the page’s items and their keys; a choice runs and closes it', async () => {
    const runs: string[] = []
    const { wrapper } = mountTable({ rowMenu: items(runs) })
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: 'ArrowDown' })
    await settle()
    expect(key(active() as HTMLElement, { key: 'F10', shiftKey: true }).defaultPrevented).toBe(true)
    await settle()
    expect(menu()?.textContent).toContain('Details')
    expect(menu()?.textContent).toContain('⌥O')
    const details = [...document.querySelectorAll('[role="menuitem"]')].find((e) => e.textContent.includes('Details'))
    ;(details as HTMLElement).click()
    await settle()
    expect(runs).toEqual(['details 2'])
    expect(menu()).toBeNull()
  })
  it('a right-click on a block makes it active and opens its menu', async () => {
    const runs: string[] = []
    const { wrapper } = mountTable({ rowMenu: items(runs) })
    await settle()
    const third = bodies(wrapper)[2]?.find('td:nth-child(4)').element as HTMLElement
    const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true })
    third.dispatchEvent(e)
    expect(e.defaultPrevented).toBe(true)
    await settle()
    expect(menu()).not.toBeNull()
    const del = [...document.querySelectorAll('[role="menuitem"]')].find((x) => x.textContent.includes('Delete'))
    ;(del as HTMLElement).click()
    await settle()
    expect(runs).toEqual(['delete 3'])
  })
  it('closes when its row leaves the data (verifier F4)', async () => {
    const { wrapper, base } = mountTable({ rowMenu: items([]) })
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: 'F10', shiftKey: true })
    await settle()
    expect(menu()).not.toBeNull()
    await wrapper.setProps({ tableProps: { ...base, rowMenu: items([]), blocks: makeBlocks(20).slice(1) } })
    await settle()
    expect(menu()).toBeNull()
  })
  it('stays open when the data is read again with its row (verifier F4)', async () => {
    const { wrapper, base } = mountTable({ rowMenu: items([]) })
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: 'F10', shiftKey: true })
    await settle()
    await wrapper.setProps({ tableProps: { ...base, rowMenu: items([]), blocks: makeBlocks(20) } })
    await settle()
    expect(menu()).not.toBeNull()
  })
  it('must not pass: a table with no row menu takes neither Shift+F10 nor a right-click, and draws no ⋯', async () => {
    const { wrapper } = mountTable()
    await settle()
    expect(wrapper.find('button[aria-haspopup="menu"]').exists()).toBe(false)
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: 'F10', shiftKey: true }).defaultPrevented).toBe(false)
    const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true })
    cell.dispatchEvent(e)
    expect(e.defaultPrevented).toBe(false)
  })
})

describe('S0233: the header checkbox and ⌘A (v0.3 inventory 5.2)', () => {
  const header = (w: VueWrapper) => w.find('th [role="checkbox"]')
  it('selects every loaded block, shows a dash when some are, and clears when all are', async () => {
    const { wrapper } = mountTable()
    await settle()
    expect(header(wrapper).attributes('aria-checked')).toBe('false')
    expect(header(wrapper).attributes('aria-label')).toBe('Select all loaded transactions')
    expect(header(wrapper).attributes('tabindex')).toBe('-1')
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    key(cell, { key: ' ' })
    await settle()
    expect(header(wrapper).attributes('aria-checked')).toBe('mixed')
    await header(wrapper).trigger('click')
    await settle()
    expect(header(wrapper).attributes('aria-checked')).toBe('true')
    expect(wrapper.findAll('tbody tr[aria-selected="false"]')).toHaveLength(0)
    await header(wrapper).trigger('click')
    await settle()
    expect(header(wrapper).attributes('aria-checked')).toBe('false')
    expect(tabStops(wrapper)).toHaveLength(1)
  })
  it('⌘A selects every loaded block from the keyboard', async () => {
    const { wrapper } = mountTable()
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: 'a', metaKey: true }).defaultPrevented).toBe(true)
    await settle()
    expect(header(wrapper).attributes('aria-checked')).toBe('true')
  })
  it('a table that selects nothing has no header checkbox and leaves ⌘A alone', async () => {
    const { wrapper } = mountTable({ selectable: false })
    await settle()
    expect(header(wrapper).exists()).toBe(false)
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: 'a', metaKey: true }).defaultPrevented).toBe(false)
  })
})

describe('S0233: the page’s keys and the `?` group "This table"', () => {
  const shellRegistry = () =>
    createKeyRegistry(
      [{ name: 'Go to', rows: [{ what: 'Dashboards', keys: '⌘1' }] }],
      [{ key: '1', mod: true }, { key: 'k', mod: true }, { key: '?' }, { key: 't', alt: true }, { key: 'Escape' }],
    )
  it('a page key runs with the active block, is marked handled, and never fires from a field', async () => {
    const seen: string[] = []
    const keys = [
      {
        key: { key: 'o', alt: true },
        label: 'Open the details',
        run: (c: { block: { n: number } | null }) => seen.push(String(c.block?.n)),
      },
    ]
    const { wrapper } = mountTable({ keys }, {}, shellRegistry())
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    // ⌥O by its place: a Mac types ø for it (S0237, the owner's rule)
    expect(key(cell, { key: 'ø', code: 'KeyO', altKey: true }).defaultPrevented).toBe(true)
    expect(seen).toEqual(['1'])
    expect(key(cell, { key: 'o', code: 'KeyO' }).defaultPrevented).toBe(false) // a bare o is not the page's
    const field = document.createElement('input')
    wrapper.find('td').element.append(field)
    expect(key(field, { key: 'ø', code: 'KeyO', altKey: true }).defaultPrevented).toBe(false)
    expect(seen).toEqual(['1'])
  })
  it('lists the table’s keys and the page’s while the table is mounted', async () => {
    const registry = shellRegistry()
    const keys = [{ key: { key: 'o', alt: true }, label: 'Open the details', run: () => undefined }]
    const { wrapper } = mountTable({ keys, rowMenu: () => [], onOpen: () => undefined }, {}, registry)
    await settle()
    const group = registry.groups.value.find((g) => g.name === 'This table')
    const rows = Object.fromEntries((group?.rows ?? []).map((r) => [r.what, r.keys]))
    expect(rows['Previous or next row']).toBe('↑ ↓')
    expect(rows['Select or clear the row']).toBe('Space')
    expect(rows['Select all loaded rows']).toBe('⌘A')
    expect(rows['Open the row’s menu']).toBe('⇧F10')
    expect(rows['Open the row']).toBe('Enter')
    expect(rows['Open the details']).toBe('⌥O')
    expect(rows['Go to the filter bar']).toBeUndefined() // no filter bar on this page
    wrapper.unmount()
    expect(registry.groups.value.map((g) => g.name)).toEqual(['Go to'])
  })
  it('a page may name the group after itself (S0337 BL-0633: board 11 lists the Accounts keys under "Accounts")', async () => {
    const registry = shellRegistry()
    const keys = [{ key: { key: 'o', alt: true }, label: 'Open the details', run: () => undefined }]
    const { wrapper } = mountTable({ keys, keysTitle: 'Accounts' }, {}, registry)
    await settle()
    expect(registry.groups.value.map((g) => g.name)).toEqual(['Go to', 'Accounts'])
    const rows = registry.groups.value.find((g) => g.name === 'Accounts')?.rows ?? []
    expect(rows.map((r) => r.what)).toContain('Previous or next row')
    expect(rows.map((r) => r.what)).toContain('Open the details')
    wrapper.unmount()
  })
  it('must not pass (O4): a page key equal to a shell chord or a table key throws in development and tests', () => {
    for (const chord of [{ key: 'k', mod: true }, { key: '?' }, { key: ' ' }, { key: 'c', mod: true }]) {
      const keys = [{ key: chord, label: 'Shadow', run: () => undefined }]
      expect(() => mountTable({ keys }, {}, shellRegistry()), JSON.stringify(chord)).toThrow(/DataTable: the page key/)
    }
  })
})

describe('S0224: focus restore by row id (B.1.5; the neighbour rule, B.1.16 Q2)', () => {
  const without = (...gone: string[]) => makeBlocks(20).filter((b) => !gone.includes(b.id))
  const tbodyOf = (el: Element | null) => el?.closest('tbody') ?? null
  const isBlock = (el: Element | null, id: string) => tbodyOf(el)?.id.endsWith(`-b-${encodeURIComponent(id)}`) === true
  /** Focuses block `n` (0-based) by keys from the first. */
  async function focusBlock(wrapper: VueWrapper, n: number): Promise<void> {
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    for (let i = 0; i < n; i++) {
      key(active() as HTMLElement, { key: 'ArrowDown' })
      await settle()
    }
  }
  const table = (w: VueWrapper) =>
    (w.findComponent(DataTable as never) as VueWrapper).vm as unknown as { activeCell(): HTMLElement | null }

  it('S0257: activateBlock(id) makes a loaded block the active one and focuses it (Activity’s ⌥J); an unknown id moves nothing', async () => {
    const { wrapper } = mountTable()
    await settle()
    await focusBlock(wrapper, 0)
    const vm = (wrapper.findComponent(DataTable as never) as VueWrapper).vm as unknown as {
      activateBlock(id: string): Promise<boolean>
    }
    expect(await vm.activateBlock('t5')).toBe(true)
    await settle()
    expect(isBlock(active(), 't5')).toBe(true)
    expect(active()?.getAttribute('tabindex')).toBe('0')
    expect(tabStops(wrapper)).toHaveLength(1)
    expect(await vm.activateBlock('nowhere')).toBe(false)
    await settle()
    expect(isBlock(active(), 't5')).toBe(true)
  })
  it('the focused row leaves the data: focus goes to the row now at its place', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await focusBlock(wrapper, 2)
    expect(isBlock(active(), 't2')).toBe(true)
    await wrapper.setProps({ tableProps: { ...base, blocks: without('t2') } })
    await settle()
    expect(isBlock(active(), 't3')).toBe(true)
    expect(active()?.getAttribute('tabindex')).toBe('0')
    expect(tabStops(wrapper)).toHaveLength(1)
  })
  it('the focused last row leaves: focus goes to the new last row', async () => {
    const blocks = makeBlocks(4)
    const { wrapper, base } = mountTable({ blocks, total: 4 })
    await settle()
    await focusBlock(wrapper, 3)
    await wrapper.setProps({ tableProps: { ...base, blocks: blocks.slice(0, 2) } })
    await settle()
    expect(isBlock(active(), 't1')).toBe(true)
  })
  it('two changes before a render restore from the first position (t1 then t2 gone: t3)', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await focusBlock(wrapper, 1)
    void wrapper.setProps({ tableProps: { ...base, blocks: without('t1') } })
    await wrapper.setProps({ tableProps: { ...base, blocks: without('t1', 't2') } })
    await settle()
    expect(isBlock(active(), 't3')).toBe(true)
  })
  it('remapFocus: a save that rewrote the id keeps focus on the same transaction', async () => {
    const moved = makeBlocks(20).map((b) => (b.id === 't1' ? { ...b, id: 'rewritten' } : b))
    const seen: string[] = []
    const remapFocus = (old: string) => {
      seen.push(old)
      return old === 't1' ? 'rewritten' : null
    }
    const { wrapper, base } = mountTable({ remapFocus })
    await settle()
    await focusBlock(wrapper, 1)
    await wrapper.setProps({
      tableProps: {
        ...base,
        remapFocus,
        blocks: [...moved.slice(0, 1), ...moved.slice(2, 9), moved[1], ...moved.slice(9)],
      },
    })
    await settle()
    expect(seen).toEqual(['t1'])
    expect(isBlock(active(), 'rewritten')).toBe(true)
  })
  it('remapFocus naming an id the data lacks, or null, falls back to the neighbour', async () => {
    for (const answer of ['nowhere', null]) {
      const remapFocus = () => answer
      const { wrapper, base } = mountTable({ remapFocus })
      await settle()
      await focusBlock(wrapper, 1)
      await wrapper.setProps({ tableProps: { ...base, remapFocus, blocks: without('t1') } })
      await settle()
      expect(isBlock(active(), 't2'), String(answer)).toBe(true)
      wrapper.unmount()
    }
  })
  it('a remapFocus that throws: the neighbour still gets focus and the error is not swallowed', async () => {
    const errors: unknown[] = []
    const remapFocus = () => {
      throw new Error('page bug')
    }
    const { wrapper, base } = mountTable({ remapFocus }, {}, null, {}, errors)
    await settle()
    await focusBlock(wrapper, 1)
    await wrapper.setProps({ tableProps: { ...base, remapFocus, blocks: without('t1') } })
    await settle()
    expect(isBlock(active(), 't2')).toBe(true)
    expect(String(errors[0])).toContain('page bug')
  })
  it('no block left while focused: focus goes to the table’s region, which is no Tab stop', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await focusBlock(wrapper, 1)
    await wrapper.setProps({ tableProps: { ...base, blocks: [] } })
    await settle()
    expect(active()?.getAttribute('role')).toBe('region')
    expect(active()?.getAttribute('tabindex')).toBe('-1')
    expect(active()?.getAttribute('aria-label')).toBe('Transactions')
  })
  it('must not pass: no block left while focus is elsewhere moves no focus', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await focusBlock(wrapper, 1)
    const outside = document.createElement('button')
    document.body.append(outside)
    outside.focus()
    await wrapper.setProps({ tableProps: { ...base, blocks: [] } })
    await settle()
    expect(active()).toBe(outside)
  })
  it('the ⋯ menu open on a row that leaves: the menu closes and focus goes to the neighbour', async () => {
    const rowMenu = () => [{ label: 'Details', run: () => undefined }]
    const { wrapper, base } = mountTable({ rowMenu })
    await settle()
    await focusBlock(wrapper, 1)
    key(active() as HTMLElement, { key: 'F10', shiftKey: true })
    await settle()
    expect(document.querySelector('[role="menu"]')).not.toBeNull()
    expect(tbodyOf(active())).toBeNull()
    await wrapper.setProps({ tableProps: { ...base, rowMenu, blocks: without('t1') } })
    await settle()
    expect(document.querySelector('[role="menu"]')).toBeNull()
    expect(isBlock(active(), 't2')).toBe(true)
  })
  it('the ⋯ menu open on the last row left: the menu closes and focus goes to the region, not the page', async () => {
    const rowMenu = () => [{ label: 'Details', run: () => undefined }]
    const blocks = makeBlocks(1)
    const { wrapper, base } = mountTable({ rowMenu, blocks, total: 1 })
    await settle()
    await focusBlock(wrapper, 0)
    key(active() as HTMLElement, { key: 'F10', shiftKey: true })
    await settle()
    expect(document.querySelector('[role="menu"]')).not.toBeNull()
    await wrapper.setProps({ tableProps: { ...base, rowMenu, blocks: [] } })
    await settle()
    expect(document.querySelector('[role="menu"]')).toBeNull()
    expect(active()?.getAttribute('role')).toBe('region')
  })
  it('activeCell(): a dialog’s return target, the neighbour once its row went (focus was in the dialog)', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await focusBlock(wrapper, 1)
    expect(table(wrapper).activeCell()).toBe(active())
    const dialog = document.createElement('button')
    document.body.append(dialog)
    dialog.focus()
    await wrapper.setProps({ tableProps: { ...base, blocks: without('t1') } })
    await settle()
    expect(active()).toBe(dialog)
    const cell = table(wrapper).activeCell()
    expect(isBlock(cell, 't2')).toBe(true)
    expect(cell?.getAttribute('tabindex')).toBe('0')
  })
  it('activeCell() with no block left: the table’s region, focusable for the dialog that asks (verifier Q1)', async () => {
    const { wrapper, base } = mountTable()
    await settle()
    await wrapper.setProps({ tableProps: { ...base, blocks: [] } })
    await settle()
    const target = table(wrapper).activeCell()
    expect(target?.getAttribute('role')).toBe('region')
    target?.focus()
    expect(active()).toBe(target)
    expect(active()?.getAttribute('tabindex')).toBe('-1')
  })
  it('P9 (the table’s half): new data with the same ids keeps the active row, its focus and the scroll offset', async () => {
    const { wrapper, base } = mountTable({ blocks: makeBlocks(200), total: 200 })
    await settle()
    const region = wrapper.find('[role="region"]').element as HTMLElement
    await focusBlock(wrapper, 3)
    const focused = active()
    region.scrollTop = 220
    await settle()
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(200), total: 200 } })
    await settle()
    expect(active()).toBe(focused)
    expect(region.scrollTop).toBe(220)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
  it('a restore never scrolls: the neighbour is drawn where it is (pinned), the view stays', async () => {
    const { wrapper, base } = mountTable({ blocks: makeBlocks(200), total: 200 })
    await settle()
    const region = wrapper.find('[role="region"]').element as HTMLElement
    await focusBlock(wrapper, 1)
    region.scrollTop = 4000
    region.dispatchEvent(new Event('scroll'))
    await settle()
    const blocks = makeBlocks(200).filter((b) => b.id !== 't1')
    await wrapper.setProps({ tableProps: { ...base, blocks, total: 199 } })
    await settle()
    expect(isBlock(active(), 't2')).toBe(true)
    expect(region.scrollTop).toBe(4000)
  })
})

// --- S0225 -----------------------------------------------------------------------------------------------------

describe('S0225: per-table settings, the column menu, resize and density (B.1.4; fixes S.6)', () => {
  /** A settings store as the app's port gives it (one workspace's keys), recording its writes. */
  function store(data: Record<string, unknown> = {}) {
    const writes: [string, unknown][] = []
    const removes: string[] = []
    return {
      data,
      writes,
      removes,
      settings: {
        read: (id: string) => data[id],
        write: (id: string, value: unknown) => {
          writes.push([id, JSON.parse(JSON.stringify(value)) as unknown])
          data[id] = JSON.parse(JSON.stringify(value)) as unknown
        },
        remove: (id: string) => {
          removes.push(id)
          Reflect.deleteProperty(data, id)
        },
      },
    }
  }
  const headers = (w: VueWrapper) =>
    w
      .findAll('thead th')
      .map((th) => th.text())
      .filter((t) => t !== '' && t !== 'Actions')
  const colWidth = (w: VueWrapper, header: string) => {
    const i = w.findAll('thead th').findIndex((th) => th.text() === header)
    return (w.findAll('colgroup col')[i]?.element as HTMLElement | undefined)?.style.width
  }
  const columnsButton = (w: VueWrapper) => w.findAll('button').find((b) => b.text().startsWith('Columns'))
  const items = () => [...document.querySelectorAll<HTMLElement>('[role="menu"] [role^="menuitem"]')]
  const item = (text: string) => items().find((e) => e.textContent.trim().startsWith(text))
  async function openMenu(w: VueWrapper): Promise<void> {
    const button = columnsButton(w)?.element as HTMLElement
    button.focus()
    key(button, { key: 'Enter' })
    await settle()
  }
  const DEFAULT = ['#', 'Date', 'Payee', 'Narration', 'Account', 'Amount', 'Currency']

  it('no tableId: no Columns button, and the page’s defaults (Flag and Memo hidden by default)', async () => {
    const { wrapper } = mountTable({}, { settings: () => store().settings })
    await settle()
    expect(columnsButton(wrapper)).toBeUndefined()
    expect(headers(wrapper)).toEqual(DEFAULT)
  })

  it('reads its settings through the port by its id, at mount: order, hidden, widths, density', async () => {
    const s = store({
      transactions: {
        v: 1,
        order: ['n', 'date', 'flag', 'narration', 'payee', 'memo', 'account', 'amount', 'currency'],
        hidden: ['currency', 'memo', 'flag'],
        widths: { payee: 300 },
        density: 'compact',
      },
    })
    const { wrapper } = mountTable({ tableId: 'transactions', densityToggle: true }, { settings: () => s.settings })
    await settle()
    expect(headers(wrapper)).toEqual(['#', 'Date', 'Narration', 'Payee', 'Account', 'Amount'])
    expect(colWidth(wrapper, 'Payee')).toBe('300px')
    expect(wrapper.find('.density-compact').exists()).toBe(true)
    expect(s.writes).toEqual([]) // reading writes nothing
  })

  it('a stored value it cannot read gives the defaults and says nothing', async () => {
    const s = store({ transactions: { v: 2, order: ['currency'], hidden: ['payee'], widths: {}, density: 'compact' } })
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    expect(headers(wrapper)).toEqual(DEFAULT)
    expect(wrapper.find('.density-compact').exists()).toBe(false)
    expect(toastEntries.value).toEqual([])
    expect(s.writes).toEqual([])
  })

  it('the menu: a check per column the user may hide, "always" on the others, never the checkbox or ⋯', async () => {
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => store().settings })
    await settle()
    await openMenu(wrapper)
    const checks = items().filter((e) => !e.textContent.includes('always') && !e.textContent.includes('Reset'))
    expect(checks.map((e) => [e.textContent.trim().split(/\s/)[0], e.getAttribute('aria-checked')])).toEqual([
      ['#', 'true'],
      ['Flag', 'false'],
      ['Payee', 'true'],
      ['Narration', 'true'],
      ['Memo', 'false'],
      ['Currency', 'true'],
    ])
    // always shown: a checked item whose name says "always", still reachable by ↑/↓ (not disabled, so not skipped);
    // Space on it changes nothing (below)
    for (const name of ['Date', 'Account', 'Amount']) {
      expect(item(name)?.getAttribute('aria-checked'), name).toBe('true')
      expect(item(name)?.hasAttribute('data-disabled'), name).toBe(false)
      expect(item(name)?.textContent, name).toContain('always')
    }
    expect(items().every((e) => e.getAttribute('role') === 'menuitemcheckbox' || e.textContent.includes('Reset'))).toBe(
      true,
    )
    expect(items().some((e) => e.textContent.includes('Selected'))).toBe(false)
    expect(item('Comfortable')).toBeUndefined() // no density without densityToggle
  })

  it('Space on a column shows it; the menu stays open; one write, under the table’s id', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    item('Flag')?.click()
    await settle()
    expect(headers(wrapper)).toContain('Flag')
    expect(document.querySelector('[role="menu"]')).not.toBeNull()
    expect(s.writes).toHaveLength(1)
    expect(s.writes[0]?.[0]).toBe('transactions')
    expect((s.writes[0]?.[1] as { hidden: string[] }).hidden).toEqual(['memo'])
  })

  it('a column that is always shown: Space changes nothing and writes nothing', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    item('Date')?.click()
    await settle()
    expect(headers(wrapper)).toEqual(DEFAULT)
    expect(s.writes).toEqual([])
  })

  it('⌥↓ moves the focused column one place, keeps focus on it, and says where', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    const payee = item('Payee') as HTMLElement
    payee.focus()
    expect(key(payee, { key: 'ArrowDown', altKey: true }).defaultPrevented).toBe(true)
    await settle()
    expect(headers(wrapper)).toEqual(['#', 'Date', 'Narration', 'Payee', 'Account', 'Amount', 'Currency'])
    expect(active()?.textContent.trim().startsWith('Payee')).toBe(true)
    expect(wrapper.text()).toContain('Payee moved to place 5 of 9.')
    expect((s.writes.at(-1)?.[1] as { order: string[] }).order.indexOf('payee')).toBe(4)
  })

  it('R2-D33: → widens the focused column by 16 px and reads the width out; ← narrows it, never below its minimum', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    const payee = item('Payee') as HTMLElement
    payee.focus()
    expect(key(payee, { key: 'ArrowRight' }).defaultPrevented).toBe(true)
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('186px')
    expect(wrapper.text()).toContain('Payee, 186 pixels')
    // the stepper shows the width on the item
    expect(item('Payee')?.querySelector('.ft-col-width')?.textContent.trim()).toBe('186')
    for (let i = 0; i < 12; i++) key(active() as HTMLElement, { key: 'ArrowLeft' })
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('80px')
    // must not pass: at its minimum it says so and stays
    expect(wrapper.text()).toContain('Payee is at its narrowest, 80 pixels.')
    // the menu stays open and focus stays on the item
    expect(active()?.textContent.trim().startsWith('Payee')).toBe(true)
  })

  it('R2-D33: the − and + of a column’s stepper change its width by pointer, without showing or hiding it', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    const plus = item('Payee')?.querySelector<HTMLElement>('.ft-step-wider')
    const minus = item('Payee')?.querySelector<HTMLElement>('.ft-step-narrower')
    expect(plus?.getAttribute('aria-hidden')).toBe('true') // the keys are ← → on the item; these are for a pointer
    plus?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true }))
    plus?.click()
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('186px')
    expect(item('Payee')?.getAttribute('aria-checked')).toBe('true') // still shown: the press is not the check's
    minus?.click()
    minus?.click()
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('154px')
    expect(item('Payee')).toBeDefined() // the menu is still open
  })

  it('R2-D33: a column that cannot be resized has no stepper; ← → on it say so', async () => {
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => store().settings })
    await settle()
    await openMenu(wrapper)
    const n = item('#') as HTMLElement
    expect(n.querySelector('.ft-step-wider, .ft-step-narrower')).toBeNull()
    n.focus()
    key(n, { key: 'ArrowRight' })
    await settle()
    expect(wrapper.text()).toContain('# cannot be resized.')
  })

  it('density: Compact sets the compact tokens on the table and is stored; only with densityToggle', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions', densityToggle: true }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    expect(item('Comfortable')?.getAttribute('aria-checked')).toBe('true')
    item('Compact')?.click()
    await settle()
    expect(wrapper.find('.density-compact').exists()).toBe(true)
    expect((s.writes.at(-1)?.[1] as { density: string }).density).toBe('compact')
  })

  it('"Reset this table" removes the key and says so with Undo, which writes the earlier value back (O8)', async () => {
    const before = {
      v: 1,
      order: ['n', 'date', 'flag', 'narration', 'payee', 'memo', 'account', 'amount', 'currency'],
      hidden: ['flag', 'memo'],
      widths: { payee: 300 },
      density: 'comfortable',
    }
    const s = store({ transactions: before })
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    item('Reset this table')?.click()
    await settle()
    expect(s.removes).toEqual(['transactions'])
    expect(headers(wrapper)).toEqual(DEFAULT)
    expect(colWidth(wrapper, 'Payee')).toBe('170px')
    expect(document.querySelector('[role="menu"]')).toBeNull()
    const toast = toastEntries.value[0]
    expect(toast?.title).toBe('Table settings reset.')
    expect(toast?.action?.label).toBe('Undo')
    toast?.action?.run()
    await settle()
    expect(s.writes).toEqual([['transactions', before]])
    expect(headers(wrapper)).toEqual(['#', 'Date', 'Narration', 'Payee', 'Account', 'Amount', 'Currency'])
    expect(colWidth(wrapper, 'Payee')).toBe('300px')
  })

  it('Undo after the workspace changed writes to the table’s own workspace, never to the one open now', async () => {
    const a = store({ transactions: { v: 1, order: [], hidden: [], widths: { payee: 300 }, density: 'comfortable' } })
    const b = store()
    let open = a.settings
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => open })
    await settle()
    await openMenu(wrapper)
    item('Reset this table')?.click()
    await settle()
    open = b.settings
    toastEntries.value[0]?.action?.run()
    await settle()
    expect(a.writes).toHaveLength(1)
    expect(b.writes).toEqual([])
  })

  it('without a settings port the menu still works, for this visit only', async () => {
    const { wrapper } = mountTable({ tableId: 'transactions' })
    await settle()
    await openMenu(wrapper)
    item('Flag')?.click()
    await settle()
    expect(headers(wrapper)).toContain('Flag')
  })

  it('a drag on a header’s grip: the width follows live, never below the minimum, written once at its end; no block redrawn (P3)', async () => {
    const s = store()
    const { wrapper, renders } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    const th = wrapper.findAll('thead th').find((x) => x.text() === 'Payee')
    const grip = th?.find('.ft-grip').element as HTMLElement
    expect(grip.getAttribute('aria-hidden')).toBe('true')
    renders.length = 0
    const pointer = (type: string, clientX: number) =>
      grip.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX, pointerId: 1, button: 0 }))
    pointer('pointerdown', 500)
    pointer('pointermove', 530)
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('200px')
    pointer('pointermove', 100)
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('80px')
    expect(s.writes).toEqual([])
    pointer('pointerup', 100)
    await settle()
    expect(s.writes).toHaveLength(1)
    expect((s.writes[0]?.[1] as { widths: Record<string, number> }).widths).toEqual({ payee: 80 })
    expect(renders).toEqual([])
  })

  it('no grip on a column that is not resizable (#), nor on the checkbox column', async () => {
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => store().settings })
    await settle()
    const ths = wrapper.findAll('thead th')
    expect(ths[0]?.find('.ft-grip').exists()).toBe(false)
    expect(
      ths
        .find((x) => x.text() === '#')
        ?.find('.ft-grip')
        .exists(),
    ).toBe(false)
    expect(
      ths
        .find((x) => x.text() === 'Date')
        ?.find('.ft-grip')
        .exists(),
    ).toBe(true)
  })

  it('a press on a grip with no move writes nothing', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    const grip = wrapper.find('thead .ft-grip').element as HTMLElement
    grip.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: 10, pointerId: 1, button: 0 }))
    grip.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 10, pointerId: 1, button: 0 }))
    await settle()
    expect(s.writes).toEqual([])
  })

  // --- the verifier's round (S0225 V1-V3, Q1, Q2; repros adopted) ---------------------------------------------------
  const gripOf = (w: VueWrapper, header: string) =>
    w
      .findAll('thead th')
      .find((x) => x.text() === header)
      ?.find('.ft-grip').element as HTMLElement
  const pointerOn =
    (grip: HTMLElement) =>
    (type: string, clientX: number, pointerId = 7) =>
      grip.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX, pointerId, button: 0 }))

  it('V1: the Reset toast leaves with its table, so no Undo can restore settings the next table does not show', async () => {
    const before = { v: 1, order: [], hidden: [], widths: { payee: 300 }, density: 'comfortable' }
    const s = store({ transactions: before })
    const first = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(first.wrapper)
    item('Reset this table')?.click()
    await settle()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Table settings reset.'])
    first.wrapper.unmount() // the page left, or the workspace switched (the RouterView is keyed by it)
    await settle()
    expect(toastEntries.value).toEqual([])
    const second = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    expect(colWidth(second.wrapper, 'Payee')).toBe('170px')
    expect(s.data['transactions']).toBeUndefined()
  })

  it('V1b: Undo runs once; a second press writes nothing', async () => {
    const s = store({ transactions: { v: 1, order: [], hidden: [], widths: { payee: 300 }, density: 'comfortable' } })
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    await openMenu(wrapper)
    item('Reset this table')?.click()
    await settle()
    const undo = toastEntries.value[0]?.action
    undo?.run()
    undo?.run()
    await settle()
    expect(s.writes).toHaveLength(1)
    expect(colWidth(wrapper, 'Payee')).toBe('300px')
  })

  it('Q1: two tables reset at once keep two toasts, each naming its table, each Undo its own', async () => {
    const s = store({
      transactions: { v: 1, order: [], hidden: [], widths: { payee: 300 }, density: 'comfortable' },
      import: { v: 1, order: [], hidden: [], widths: { payee: 250 }, density: 'comfortable' },
    })
    const a = mountTable({ tableId: 'transactions', label: 'Transactions' }, { settings: () => s.settings })
    const b = mountTable({ tableId: 'import', label: 'Import' }, { settings: () => s.settings })
    await settle()
    await openMenu(a.wrapper)
    item('Reset this table')?.click()
    await settle()
    await openMenu(b.wrapper)
    item('Reset this table')?.click()
    await settle()
    expect(s.removes.sort()).toEqual(['import', 'transactions'])
    const toasts = toastEntries.value
    expect(toasts).toHaveLength(2)
    expect(toasts.map((t) => t.body).sort()).toEqual([
      'The Import table shows its default columns again.',
      'The Transactions table shows its default columns again.',
    ])
    toasts.find((t) => t.body?.includes('Transactions'))?.action?.run()
    await settle()
    expect(s.writes.map((w) => w[0])).toEqual(['transactions'])
    expect(colWidth(a.wrapper, 'Payee')).toBe('300px')
    expect(colWidth(b.wrapper, 'Payee')).toBe('170px')
  })

  it('two tables with different ids on one page read and write only their own key', async () => {
    const s = store({ import: { v: 1, order: [], hidden: [], widths: { payee: 250 }, density: 'comfortable' } })
    const a = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    const b = mountTable({ tableId: 'import' }, { settings: () => s.settings })
    await settle()
    expect(colWidth(a.wrapper, 'Payee')).toBe('170px')
    expect(colWidth(b.wrapper, 'Payee')).toBe('250px')
    await openMenu(a.wrapper)
    item('Flag')?.click()
    await settle()
    expect(s.writes.map((w) => w[0])).toEqual(['transactions'])
    expect(b.wrapper.findAll('thead th').some((th) => th.text() === 'Flag')).toBe(false)
  })

  it('refused storage (the real workspace store): the defaults, the menu still works, nothing shown', async () => {
    const refuse = () => {
      throw new DOMException('refused', 'SecurityError')
    }
    const spies = [
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse),
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse),
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(refuse),
    ]
    try {
      const key = parseWorkspaceKey('0123456789abcdef')
      if (key === null) throw new Error('key')
      const real = tableSettingsStore(workspaceStorage(key))
      const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => real })
      await settle()
      expect(headers(wrapper)).toEqual(DEFAULT)
      await openMenu(wrapper)
      item('Flag')?.click()
      await settle()
      expect(headers(wrapper)).toContain('Flag')
      expect(toastEntries.value).toEqual([])
    } finally {
      for (const spy of spies) spy.mockRestore()
    }
  })

  it('V2: pointercancel stores the width reached, once', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    const p = pointerOn(gripOf(wrapper, 'Payee'))
    p('pointerdown', 500)
    p('pointermove', 540)
    p('pointercancel', 540)
    await settle()
    expect(s.writes).toHaveLength(1)
    expect((s.writes[0]?.[1] as { widths: Record<string, number> }).widths).toEqual({ payee: 210 })
  })

  it('V2: a table unmounted mid-drag stores the width reached, once', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    const p = pointerOn(gripOf(wrapper, 'Payee'))
    p('pointerdown', 500)
    p('pointermove', 520)
    await settle()
    wrapper.unmount()
    expect(s.writes).toHaveLength(1)
    expect((s.writes[0]?.[1] as { widths: Record<string, number> }).widths).toEqual({ payee: 190 })
  })

  it('V3: a second pointer on the grip during a drag is ignored', async () => {
    const s = store()
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => s.settings })
    await settle()
    const p = pointerOn(gripOf(wrapper, 'Payee'))
    p('pointerdown', 500, 1)
    p('pointerdown', 900, 2)
    p('pointermove', 520, 1)
    await settle()
    expect(colWidth(wrapper, 'Payee')).toBe('190px')
    p('pointerup', 520, 2) // the ignored pointer ends nothing
    expect(s.writes).toEqual([])
    p('pointerup', 520, 1)
    expect(s.writes).toHaveLength(1)
  })

  it('Q2: a refused ⌥ press is read out, never silent', async () => {
    const { wrapper } = mountTable({ tableId: 'transactions' }, { settings: () => store().settings })
    await settle()
    await openMenu(wrapper)
    // S1046 (R2-D33): the width's keys are ← → on the item; the order's stay ⌥↑ ⌥↓
    const press = async (name: string, k: string) => {
      const el = item(name) as HTMLElement
      el.focus()
      expect(key(el, { key: k, altKey: k === 'ArrowUp' || k === 'ArrowDown' }).defaultPrevented).toBe(true)
      await settle()
    }
    await press('#', 'ArrowRight')
    expect(wrapper.text()).toContain('# cannot be resized.')
    await press('#', 'ArrowDown')
    expect(wrapper.text()).toContain('# cannot be moved.')
    await press('Date', 'ArrowUp')
    expect(wrapper.text()).toContain('Date is already first.')
    await press('Currency', 'ArrowDown')
    expect(wrapper.text()).toContain('Currency is already last.')
  })
})

// --- S0237 -----------------------------------------------------------------------------------------------------

/** Block `id`'s `<tbody>`. */
const bodyOf = (w: VueWrapper, id: string) =>
  w.findAll('tbody').find((b) => (b.attributes('id') ?? '').endsWith(`-b-${id}`))?.element as HTMLElement
/** The cell of block `id` at `line` and visible column `col` (0-based; the checkbox column is 0). */
const cellOf = (w: VueWrapper, id: string, line: number, col: number) =>
  bodyOf(w, id).querySelector(
    `tr:nth-of-type(${String(line + 1)}) > td[aria-colindex="${String(col + 1)}"]`,
  ) as HTMLElement
const headerCell = (w: VueWrapper, name: string) =>
  w.findAll('thead th').find((x) => x.text().replace(/[↑↓]/g, '').trim() === name)?.element as HTMLElement
/** Where focus is: the block, the line and the visible column (0-based) of the focused cell. */
function where(): { id: string; line: number; col: number } | null {
  const el = active()
  if (!(el instanceof HTMLTableCellElement) || el.tagName !== 'TD') return null
  const body = el.closest('tbody')
  const tr = el.closest('tr')
  if (body === null || tr === null) return null
  return {
    id: decodeURIComponent(body.id.replace(/^.*-b-/, '')),
    line: [...body.querySelectorAll('tr')].indexOf(tr),
    col: Number(el.getAttribute('aria-colindex')) - 1,
  }
}
// The specimen's visible columns with the checkbox: 0 ✓, 1 #, 2 Date, 3 Payee, 4 Narration, 5 Account, 6 Amount,
// 7 Currency. Date, Payee and Amount are sortable; Date, Payee, Narration, Account and Amount editable.
const PAYEE = 3
const ACCOUNT = 5
const AMOUNT = 6

describe('S0237: sort headers (B.1.4, B.1.5; SQ5: the server sorts)', () => {
  function sorted(more: Record<string, unknown> = {}) {
    const sorts: unknown[] = []
    const m = mountTable({
      sort: { key: 'date', direction: 'desc' },
      onSort: (s: unknown) => sorts.push(s),
      ...more,
    })
    return { ...m, sorts }
  }
  it('the sorted header shows its direction with aria-sort; the other headers carry none', async () => {
    const { wrapper } = sorted()
    await settle()
    const date = headerCell(wrapper, 'Date')
    expect(date.getAttribute('aria-sort')).toBe('descending')
    expect(date.textContent).toContain('↓')
    expect(wrapper.findAll('thead th[aria-sort]')).toHaveLength(1)
    expect(headerCell(wrapper, 'Payee').textContent).not.toMatch(/[↑↓]/)
  })
  it('↑ on the first row reaches the sorted header; → the next sortable one; Enter asks for the next sort', async () => {
    const { wrapper, sorts } = sorted()
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    expect(key(first, { key: 'ArrowUp' }).defaultPrevented).toBe(true)
    await settle()
    expect(active()).toBe(headerCell(wrapper, 'Date'))
    expect(tabStops(wrapper).map((t) => t.element)).toEqual([headerCell(wrapper, 'Date')])
    key(active() as HTMLElement, { key: 'ArrowRight' })
    await settle()
    expect(active()).toBe(headerCell(wrapper, 'Payee'))
    key(active() as HTMLElement, { key: 'ArrowRight' })
    await settle()
    expect(active()).toBe(headerCell(wrapper, 'Amount')) // Narration and Account are not sortable
    expect(key(active() as HTMLElement, { key: 'Enter' }).defaultPrevented).toBe(true)
    expect(sorts).toEqual([{ key: 'amount', direction: 'asc' }])
  })
  it('Enter on the sorted header reverses it; the page’s new sort moves aria-sort; focus stays on the header', async () => {
    const { wrapper, base, sorts } = sorted()
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowUp' })
    await settle()
    key(active() as HTMLElement, { key: 'Enter' })
    expect(sorts).toEqual([{ key: 'date', direction: 'asc' }])
    await wrapper.setProps({ tableProps: { ...base, sort: { key: 'date', direction: 'asc' } } })
    await settle()
    expect(headerCell(wrapper, 'Date').getAttribute('aria-sort')).toBe('ascending')
    expect(headerCell(wrapper, 'Date').textContent).toContain('↑')
    expect(active()).toBe(headerCell(wrapper, 'Date'))
  })
  it('↓ from the header returns to the first row, which takes the Tab stop again', async () => {
    const { wrapper } = sorted()
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowUp' })
    await settle()
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect(active()).toBe(first)
    expect(tabStops(wrapper).map((t) => t.element)).toEqual([first])
  })
  it('a press on a sortable header sorts it and focuses it; a press on its grip, or a header that is not sortable, does not', async () => {
    const { wrapper, sorts } = sorted({ tableId: 'transactions' })
    await settle()
    headerCell(wrapper, 'Payee').click()
    await settle()
    expect(sorts).toEqual([{ key: 'payee', direction: 'asc' }])
    expect(active()).toBe(headerCell(wrapper, 'Payee'))
    ;(headerCell(wrapper, 'Amount').querySelector('.ft-grip') as HTMLElement).click()
    headerCell(wrapper, 'Narration').click()
    await settle()
    expect(sorts).toHaveLength(1)
  })
  it('the header row lists its key in the `?` group', async () => {
    const registry = createKeyRegistry([], [])
    const { wrapper } = mountTable({ sort: null, onSort: () => undefined }, {}, registry)
    await settle()
    const rows = registry.groups.value.find((g) => g.name === 'This table')?.rows ?? []
    expect(rows.map((r) => r.what)).toContain('Sort by a column (↑ from the first row to the headers; again reverses)')
    wrapper.unmount()
  })
  it('must not pass: without onSort no header is a stop, none says it sorts, and ↑ on the first row stays', async () => {
    const { wrapper } = mountTable({ sort: { key: 'date', direction: 'desc' } })
    await settle()
    expect(wrapper.findAll('thead th[tabindex]')).toHaveLength(0)
    expect(wrapper.findAll('thead th[aria-sort]')).toHaveLength(0)
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowUp' })
    await settle()
    expect(active()).toBe(first)
  })
  it('must not pass: a refetch while the header has focus moves no focus to a row', async () => {
    const { wrapper, base } = sorted()
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowUp' })
    await settle()
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20).filter((b) => b.id !== 't0') } })
    await settle()
    expect(active()).toBe(headerCell(wrapper, 'Date'))
  })
})

describe('S0237: cell mode moves (B.1.5; v0.3 inventory 8.2-8.6)', () => {
  const cellTable = (more: Record<string, unknown> = {}) => mountTable({ mode: 'cell', ...more })
  it('one Tab stop on a cell; ← → between columns, ↑ ↓ by line in a line column and by block in a block column', async () => {
    const { wrapper } = cellTable()
    await settle()
    expect(tabStops(wrapper)).toHaveLength(1)
    const start = tabStops(wrapper)[0]?.element as HTMLElement
    start.focus()
    expect(where()).toEqual({ id: 't0', line: 0, col: 0 })
    for (let i = 0; i < ACCOUNT; i++) key(active() as HTMLElement, { key: 'ArrowRight' })
    await settle()
    expect(where()).toEqual({ id: 't0', line: 0, col: ACCOUNT })
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect(where()).toEqual({ id: 't0', line: 1, col: ACCOUNT })
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect(where()).toEqual({ id: 't1', line: 0, col: ACCOUNT })
    key(active() as HTMLElement, { key: 'ArrowLeft' })
    await settle()
    expect(where()).toEqual({ id: 't1', line: 0, col: ACCOUNT - 1 })
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect(where()).toEqual({ id: 't2', line: 0, col: ACCOUNT - 1 })
    expect(tabStops(wrapper)).toHaveLength(1)
    expect(tabStops(wrapper)[0]?.element).toBe(active())
  })
  it('the focused cell carries the ring (the block knows its active cell); row mode’s whole-row mark is not drawn', async () => {
    const { wrapper } = cellTable()
    await settle()
    const start = tabStops(wrapper)[0]?.element as HTMLElement
    start.focus()
    key(start, { key: 'ArrowRight' })
    await settle()
    const props = wrapper
      .findAllComponents(Block)
      .map((b) => b.props() as unknown as { entry: { id: string }; activeColumn: string | null; activeLine: number })
      .filter((p) => p.activeColumn !== null)
    expect(props.map((p) => [p.entry.id, p.activeColumn, p.activeLine])).toEqual([['t0', 'n', 0]])
  })
  it('a press on a cell makes it the active cell', async () => {
    const { wrapper } = cellTable()
    await settle()
    const target = cellOf(wrapper, 't2', 1, AMOUNT)
    target.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    target.focus()
    target.click()
    await settle()
    expect(where()).toEqual({ id: 't2', line: 1, col: AMOUNT })
  })
  it('a refetch that drops the active block keeps the column and clamps the line (S0224’s rule by id)', async () => {
    const { wrapper, base } = cellTable()
    await settle()
    // t3 has three postings: its third line, Amount
    cellOf(wrapper, 't3', 2, AMOUNT).focus()
    await settle()
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20).filter((b) => b.id !== 't3') } })
    await settle()
    expect(where()).toEqual({ id: 't4', line: 1, col: AMOUNT })
  })
  it('lists the cell-mode keys in the `?` group', async () => {
    const registry = createKeyRegistry([], [])
    const { wrapper } = mountTable({ mode: 'cell' }, {}, registry)
    await settle()
    const rows = Object.fromEntries(
      (registry.groups.value.find((g) => g.name === 'This table')?.rows ?? []).map((r) => [r.what, r.keys]),
    )
    expect(rows['Previous or next column']).toBe('← →')
    expect(rows['First or last column']).toBe('Home End')
    expect(rows['Edit the cell']).toBe('Enter F2, or type')
    expect(rows['In a cell: keep and move down, right or left; cancel']).toBe('Enter Tab ⇧Tab Esc')
    expect(rows['Open the row']).toBeUndefined()
    wrapper.unmount()
  })
})

describe('S0237: the edit lifecycle with the plain text editor (B.1.5 "In an editor")', () => {
  function editing(more: Record<string, unknown> = {}, errors: unknown[] | null = null) {
    const commits: unknown[] = []
    const m = mountTable({ mode: 'cell', onCommit: (c: unknown) => commits.push(c), ...more }, {}, null, {}, errors)
    return { ...m, commits }
  }
  const editor = () => document.querySelector<HTMLInputElement>('table input')
  async function onPayee(w: VueWrapper, id = 't0') {
    cellOf(w, id, 0, PAYEE).focus()
    await settle()
  }
  it('Enter edits with the text selected; Enter keeps it, says so once, and moves down', async () => {
    const { wrapper, commits } = editing()
    await settle()
    await onPayee(wrapper)
    expect(key(active() as HTMLElement, { key: 'Enter' }).defaultPrevented).toBe(true)
    await settle()
    const input = editor() as HTMLInputElement
    expect(input).toBe(active())
    expect(input.value).toBe('Market Hall')
    expect(input.getAttribute('aria-label')).toBe('Payee')
    expect([input.selectionStart, input.selectionEnd]).toEqual([0, 'Market Hall'.length])
    input.value = 'Market Hall East'
    expect(key(input, { key: 'Enter' }).defaultPrevented).toBe(true)
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'payee', value: 'Market Hall East' }])
    expect(editor()).toBeNull()
    expect(where()).toEqual({ id: 't1', line: 0, col: PAYEE })
  })
  it('F2 edits too; Tab keeps and moves right, Shift+Tab keeps and moves left (a line column keeps its line)', async () => {
    const { wrapper, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 1, ACCOUNT).focus()
    await settle()
    key(active() as HTMLElement, { key: 'F2' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Assets:Cash'
    expect(key(editor() as HTMLElement, { key: 'Tab' }).defaultPrevented).toBe(true)
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: 1, columnId: 'account', value: 'Assets:Cash' }])
    expect(where()).toEqual({ id: 't0', line: 1, col: AMOUNT })
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = '-5.00'
    key(editor() as HTMLElement, { key: 'Tab', shiftKey: true })
    await settle()
    expect(commits.at(-1)).toEqual({ blockId: 't0', line: 1, columnId: 'amount', value: '-5.00' })
    expect(where()).toEqual({ id: 't0', line: 1, col: ACCOUNT })
  })
  it('a typed character starts an edit holding only that character, the caret after it', async () => {
    const { wrapper } = editing()
    await settle()
    await onPayee(wrapper)
    expect(key(active() as HTMLElement, { key: 'Z', shiftKey: true }).defaultPrevented).toBe(true)
    await settle()
    const input = editor() as HTMLInputElement
    expect(input.value).toBe('Z')
    expect([input.selectionStart, input.selectionEnd]).toEqual([1, 1])
  })
  it('Esc cancels with nothing committed and focus back on the cell; Esc again is the table’s (clears the selection)', async () => {
    const { wrapper, commits } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: ' ' }) // select t0
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Changed'
    expect(key(editor() as HTMLElement, { key: 'Escape' }).defaultPrevented).toBe(true)
    await settle()
    expect(commits).toEqual([])
    expect(editor()).toBeNull()
    expect(where()).toEqual({ id: 't0', line: 0, col: PAYEE })
    expect(bodyOf(wrapper, 't0').querySelector('tr')?.getAttribute('aria-selected')).toBe('true')
    expect(key(active() as HTMLElement, { key: 'Escape' }).defaultPrevented).toBe(true)
    await settle()
    expect(bodyOf(wrapper, 't0').querySelector('tr')?.getAttribute('aria-selected')).toBe('false')
  })
  it('a press elsewhere keeps the edit where it is; a switch to another window keeps editing', async () => {
    const { wrapper, commits } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const input = editor() as HTMLInputElement
    input.value = 'Away'
    const hasFocus = vi.spyOn(document, 'hasFocus').mockReturnValue(false)
    input.dispatchEvent(new FocusEvent('blur'))
    hasFocus.mockRestore()
    await settle()
    expect(commits).toEqual([])
    expect(editor()).toBe(input)
    const outside = document.createElement('button')
    document.body.append(outside)
    outside.focus()
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'payee', value: 'Away' }])
    expect(editor()).toBeNull()
    expect(active()).toBe(outside)
  })
  it('must not pass: an unchanged edit, a cancelled one, or one whose block left the data commits nothing', async () => {
    const { wrapper, base, commits } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    key(editor() as HTMLElement, { key: 'Enter' })
    await settle()
    expect(commits).toEqual([])
    expect(where()).toEqual({ id: 't1', line: 0, col: PAYEE })
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Gone'
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20).filter((b) => b.id !== 't1') } })
    await settle()
    expect(editor()).toBeNull()
    expect(commits).toEqual([])
    expect(where()).toEqual({ id: 't2', line: 0, col: PAYEE }) // the neighbour, S0224
    // the block back again: the ended edit does not come back with it
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20) } })
    await settle()
    expect(editor()).toBeNull()
    expect(commits).toEqual([])
  })
  it('must not pass: a column hidden while it is edited ends the edit with nothing kept, and it does not come back', async () => {
    const { wrapper, base, commits } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Hidden'
    await wrapper.setProps({ tableProps: { ...base, columns: COLUMNS.filter((c) => c.id !== 'payee') } })
    await settle()
    expect(editor()).toBeNull()
    await wrapper.setProps({ tableProps: { ...base } })
    await settle()
    expect(editor()).toBeNull()
    expect(commits).toEqual([])
  })
  it('a press inside the editor keeps editing', async () => {
    const { wrapper, commits } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const input = editor() as HTMLInputElement
    input.value = 'Still here'
    input.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    input.click()
    await settle()
    expect(editor()).toBe(input)
    expect(active()).toBe(input)
    expect(commits).toEqual([])
  })
  it('the same id read again keeps the editor and what was typed', async () => {
    const { wrapper, base } = editing()
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const input = editor() as HTMLInputElement
    input.value = 'Typed'
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20) } })
    await settle()
    expect(editor()).toBe(input)
    expect(input.value).toBe('Typed')
  })
  it('the owner’s rule (2026-12-04, "Typing always edits; the shortcuts move to ⌥+letter"): o edits, ⌥O runs the page’s key', async () => {
    const seen: string[] = []
    const keys = [
      { key: { key: 'o', alt: true }, label: 'Open the details', run: () => seen.push('o') },
      { key: { key: 'u', alt: true }, label: 'Next unbalanced', run: () => seen.push('u') },
    ]
    const { wrapper } = editing({ keys })
    await settle()
    await onPayee(wrapper)
    // a Mac's ⌥U is a dead key (`Dead`): matched by its place, handled, and no edit starts
    expect(key(active() as HTMLElement, { key: 'Dead', code: 'KeyU', altKey: true }).defaultPrevented).toBe(true)
    expect(key(active() as HTMLElement, { key: 'ø', code: 'KeyO', altKey: true }).defaultPrevented).toBe(true)
    await settle()
    expect(seen).toEqual(['u', 'o'])
    expect(editor()).toBeNull()
    key(active() as HTMLElement, { key: 'o', code: 'KeyO' })
    await settle()
    expect(editor()?.value).toBe('o')
    // in the editor, ⌥O is the field's (it types ø there) and runs nothing
    expect(key(editor() as HTMLElement, { key: 'ø', code: 'KeyO', altKey: true }).defaultPrevented).toBe(false)
    expect(seen).toEqual(['u', 'o'])
  })
  it('must not pass (O4, the owner’s rule): a bare letter as a page key throws in development and tests', () => {
    const keys = [{ key: { key: 'o' }, label: 'Open the details', run: () => undefined }]
    expect(() => mountTable({ mode: 'cell', keys })).toThrow(/the page key o needs ⌥/)
    expect(() => mountTable({ keys })).toThrow(/the page key o needs ⌥/) // row mode too: one rule
  })
  it('a cell that is not editable: Enter, F2 and a character do nothing', async () => {
    const { wrapper } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, 7).focus() // Currency
    await settle()
    for (const init of [{ key: 'Enter' }, { key: 'F2' }, { key: 'E', shiftKey: true }])
      expect(key(active() as HTMLElement, init).defaultPrevented, init.key).toBe(false)
    await settle()
    expect(editor()).toBeNull()
  })
  it('a double click edits the cell', async () => {
    const { wrapper } = editing()
    await settle()
    const target = cellOf(wrapper, 't1', 0, PAYEE)
    target.focus()
    target.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    target.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    await settle()
    expect((editor() as HTMLInputElement).value).toBe('City Power')
  })
  it('P3: starting an edit redraws only the edited block, and typing in it redraws none', async () => {
    const { wrapper, renders } = editing()
    await settle()
    await onPayee(wrapper, 't1')
    renders.length = 0
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    expect([...new Set(renders)]).toEqual(['t1'])
    renders.length = 0
    const input = editor() as HTMLInputElement
    input.value = 'City Power Ltd'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    expect(renders).toEqual([])
  })
  it('an onCommit that throws: the editor is closed, the move is made, and the error is not swallowed', async () => {
    const errors: unknown[] = []
    const { wrapper } = editing(
      {
        onCommit: () => {
          throw new Error('page failed')
        },
      },
      errors,
    )
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'X'
    key(editor() as HTMLElement, { key: 'Enter' })
    await settle()
    expect(editor()).toBeNull()
    expect(where()).toEqual({ id: 't1', line: 0, col: PAYEE })
    expect(errors.map((e) => (e as Error).message)).toEqual(['page failed'])
  })
  it('the edited block stays drawn while the view scrolls far away (B.1.4)', async () => {
    const { wrapper } = editing({ blocks: makeBlocks(2000) })
    await settle()
    await onPayee(wrapper)
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const region = wrapper.find('[role="region"]').element as HTMLElement
    region.scrollTop = 40_000
    region.dispatchEvent(new Event('scroll'))
    await settle()
    expect(editor()).not.toBeNull()
    expect(bodyOf(wrapper, 't0')).toBeDefined()
  })
})

describe('S0237 verifier round 1 (V1-V5), adopted', () => {
  function editing(more: Record<string, unknown> = {}) {
    const commits: unknown[] = []
    const m = mountTable({ mode: 'cell', onCommit: (c: unknown) => commits.push(c), ...more })
    return { ...m, commits }
  }
  const editor = () => document.querySelector<HTMLInputElement>('table input')

  it('S1046 (R2-D1, replacing V1): `?` on an editable cell types it, and the shell never sees it (no key list)', async () => {
    const { wrapper } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    const e = key(active() as HTMLElement, { key: '?', shiftKey: true })
    await settle()
    expect(editor()?.value).toBe('?')
    expect(e.defaultPrevented).toBe(true)
  })

  it('S1046 (R2-D1): `?` on a cell that is not editable passes on to the shell (B.1.5: `?` works from the table)', async () => {
    const { wrapper } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, 1).focus() // #, not editable
    await settle()
    const e = key(active() as HTMLElement, { key: '?', shiftKey: true })
    await settle()
    expect(editor()).toBeNull()
    expect(e.defaultPrevented).toBe(false)
  })

  it('V2: a line inserted above the edited line while editing: the edit ends, nothing names another posting', async () => {
    const { wrapper, base, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 1, ACCOUNT).focus()
    await settle()
    key(active() as HTMLElement, { key: 'F2' })
    await settle()
    expect((editor() as HTMLInputElement).value).toBe('Assets:Bank:Checking')
    ;(editor() as HTMLInputElement).value = 'Assets:Cash'
    const blocks = makeBlocks(20).map((b) =>
      b.id === 't0' ? { ...b, lines: [{ ...b.lines[0], account: 'Expenses:Inserted' }, ...b.lines] } : b,
    )
    await wrapper.setProps({ tableProps: { ...base, blocks } })
    await settle()
    expect(editor()).toBeNull()
    expect(commits).toEqual([])
    expect(where()).toEqual({ id: 't0', line: 1, col: ACCOUNT }) // focus back on the active cell
  })

  it('V2b: the edited value changed under the editor (same lines): the edit ends with nothing kept', async () => {
    const { wrapper, base, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Mine'
    const blocks = makeBlocks(20).map((b) => (b.id === 't0' ? { ...b, block: { ...b.block, payee: 'Theirs' } } : b))
    await wrapper.setProps({ tableProps: { ...base, blocks } })
    await settle()
    expect(editor()).toBeNull()
    expect(commits).toEqual([])
  })

  it('V3: the edited line removed while editing: nothing committed, no edit left behind to come back', async () => {
    const { wrapper, base, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 1, ACCOUNT).focus()
    await settle()
    key(active() as HTMLElement, { key: 'F2' })
    await settle()
    ;(editor() as HTMLInputElement).value = 'Assets:Cash'
    const shrunk = makeBlocks(20).map((b) => (b.id === 't0' ? { ...b, lines: b.lines.slice(0, 1) } : b))
    await wrapper.setProps({ tableProps: { ...base, blocks: shrunk } })
    await settle()
    const afterShrink = { editor: editor() !== null, commits: [...commits], active: active()?.tagName }
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(20) } })
    await settle()
    const afterBack = { editor: editor()?.value ?? null, commits: [...commits] }
    expect({ afterShrink, afterBack }).toEqual({
      afterShrink: { editor: false, commits: [], active: 'TD' },
      afterBack: { editor: null, commits: [] },
    })
  })

  it('V4: the active header hidden, or the table no longer sorting: the table keeps one Tab stop (INV-33)', async () => {
    const { wrapper, base } = editing({ sort: { key: 'date', direction: 'desc' }, onSort: () => undefined })
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    key(active() as HTMLElement, { key: 'ArrowUp' })
    await settle()
    expect(active()?.tagName).toBe('TH')
    const outside = document.createElement('button')
    document.body.append(outside)
    outside.focus()
    await wrapper.setProps({ tableProps: { ...base, columns: COLUMNS.filter((c) => c.id !== 'payee') } })
    await settle()
    expect(tabStops(wrapper).length).toBe(1)
    expect(tabStops(wrapper)[0]?.element.tagName).toBe('TD')
  })

  it('V4b: onSort removed while the header has focus: focus and the Tab stop go back to the rows', async () => {
    const { wrapper, base } = mountTable({ sort: null, onSort: () => undefined })
    await settle()
    const first = tabStops(wrapper)[0]?.element as HTMLElement
    first.focus()
    key(first, { key: 'ArrowUp' })
    await settle()
    expect(active()?.tagName).toBe('TH')
    await wrapper.setProps({ tableProps: { ...base, onSort: null } })
    await settle()
    expect(tabStops(wrapper).map((t) => t.element)).toEqual([first])
    expect(active()).toBe(first)
  })

  it('V5: a WebKit IME keydown (keyCode 229, isComposing false) starts no edit and runs no page key', async () => {
    const seen: string[] = []
    const keys = [{ key: { key: 'k', alt: true }, label: 'Keep', run: () => seen.push('k') }]
    const { wrapper } = editing({ keys })
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    for (const init of [
      { key: 'k', keyCode: 229 },
      { key: 'k', code: 'KeyK', altKey: true, keyCode: 229 },
    ]) {
      const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init })
      ;(active() as HTMLElement).dispatchEvent(e)
      expect(e.defaultPrevented).toBe(false)
    }
    await settle()
    expect(editor()).toBeNull()
    expect(seen).toEqual([])
  })

  it('V5b: in the editor, WebKit’s Enter that ends a composition (keyCode 229) keeps editing', async () => {
    const { wrapper, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const input = editor() as HTMLInputElement
    input.value = '日本'
    const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Enter', keyCode: 229 })
    input.dispatchEvent(e)
    await settle()
    expect(e.defaultPrevented).toBe(false)
    expect(editor()).toBe(input)
    expect(commits).toEqual([])
  })
  it('V-F: a double click inside the open editor keeps what was typed', async () => {
    const { wrapper, commits } = editing()
    await settle()
    cellOf(wrapper, 't0', 0, PAYEE).focus()
    await settle()
    key(active() as HTMLElement, { key: 'Enter' })
    await settle()
    const input = editor() as HTMLInputElement
    input.value = 'Typed words'
    input.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    input.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
    await settle()
    expect(editor()?.value).toBe('Typed words')
    key(editor() as HTMLElement, { key: 'Enter' })
    await settle()
    expect(commits).toEqual([{ blockId: 't0', line: null, columnId: 'payee', value: 'Typed words' }])
  })

  it('V-G: Enter twice on a header the page has not re-sorted asks for the same next sort twice (the page decides)', async () => {
    const sorts: unknown[] = []
    const { wrapper } = editing({ sort: null, onSort: (s: unknown) => sorts.push(s) })
    await settle()
    cellOf(wrapper, 't0', 0, AMOUNT).focus()
    await settle()
    key(active() as HTMLElement, { key: 'ArrowUp' })
    await settle()
    key(active() as HTMLElement, { key: 'Enter' })
    key(active() as HTMLElement, { key: 'Enter' })
    expect(sorts).toEqual([
      { key: 'amount', direction: 'asc' },
      { key: 'amount', direction: 'asc' },
    ])
  })
})

describe('[BL-0396] S0226: paging (the table asks for more near an end, and shows each end)', () => {
  function paging(over: Record<string, unknown> = {}) {
    const loadNext = vi.fn()
    const loadPrevious = vi.fn()
    return {
      value: {
        hasNext: true,
        hasPrevious: false,
        busy: false,
        next: 'idle',
        previous: 'idle',
        loadNext,
        loadPrevious,
        ...over,
      },
      loadNext,
      loadPrevious,
    }
  }
  const region = (w: VueWrapper) => w.get('[role="region"]').element
  /** The table acts on a wish in the next frame (after the virtualizer's anchoring): a few frames pass. */
  const frames = () => new Promise((r) => setTimeout(r, 80))

  it('asks for the next page once when the rows in view come within the overscan of the last loaded block', async () => {
    const p = paging()
    mountTable({ blocks: makeBlocks(10), paging: p.value })
    await settle()
    await frames()
    expect(p.loadNext).toHaveBeenCalledTimes(1)
    expect(p.loadPrevious).not.toHaveBeenCalled()
  })

  it.each([
    ['far from the end', {}, 200],
    ['while the read is under way', { busy: true }, 10],
    ['when the end failed (it waits for Try again)', { next: 'failed' }, 10],
    ['while that end loads', { next: 'loading' }, 10],
    ['when there is no next page', { hasNext: false }, 10],
  ])('must not pass: asks for the next page %s', async (_label, over, count) => {
    const p = paging(over)
    mountTable({ blocks: makeBlocks(count), paging: p.value })
    await settle()
    await frames()
    expect(p.loadNext).not.toHaveBeenCalled()
  })

  it('a wish gone by the next frame is not acted on (the view moved back after pages left above it)', async () => {
    const p = paging()
    const { wrapper, base } = mountTable({ blocks: makeBlocks(10), paging: p.value })
    await settle()
    await wrapper.setProps({ tableProps: { ...base, paging: { ...p.value, busy: true } } })
    await frames()
    expect(p.loadNext).not.toHaveBeenCalled()
  })

  it('asks for the previous page when the view is near the first loaded block and pages left at the top', async () => {
    const p = paging({ hasPrevious: true })
    mountTable({ blocks: makeBlocks(200), paging: p.value })
    await settle()
    await frames()
    expect(p.loadPrevious).toHaveBeenCalledTimes(1)
    expect(p.loadNext).not.toHaveBeenCalled()
  })

  it('an end being read: "Loading more…" at that end, outside the scroll region', async () => {
    const { wrapper } = mountTable({ blocks: makeBlocks(200), paging: paging({ next: 'loading' }).value })
    await settle()
    const line = wrapper.findAll('[role="status"]').find((s) => s.text() === 'Loading more…')
    expect(line).toBeDefined()
    expect(region(wrapper).contains(line?.element ?? null)).toBe(false)
    // after the region in the document: the last block's end
    expect(
      region(wrapper).compareDocumentPosition(line?.element as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })

  it('a failed next page: "Could not load more." with Try again after the table, which asks again; the rows stay; no toast', async () => {
    const p = paging({ next: 'failed' })
    const { wrapper } = mountTable({ blocks: makeBlocks(200), paging: p.value })
    await settle()
    const line = wrapper.findAll('[role="status"]').find((s) => s.text() === 'Could not load more.')
    expect(line).toBeDefined()
    const button = wrapper.findAll('button').find((b) => b.text() === 'Try again')
    expect(button).toBeDefined()
    expect(
      region(wrapper).compareDocumentPosition(button?.element as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    await button?.trigger('click')
    expect(p.loadNext).toHaveBeenCalledTimes(1)
    expect(bodies(wrapper).length).toBeGreaterThan(0)
    expect(toastEntries.value).toEqual([])
  })

  it('a failed previous page: its line and Try again before the table', async () => {
    const p = paging({ hasPrevious: true, previous: 'failed' })
    const { wrapper } = mountTable({ blocks: makeBlocks(200), paging: p.value })
    await settle()
    const button = wrapper.findAll('button').find((b) => b.text() === 'Try again')
    expect(
      region(wrapper).compareDocumentPosition(button?.element as Node) & Node.DOCUMENT_POSITION_PRECEDING,
    ).toBeTruthy()
    await button?.trigger('click')
    expect(p.loadPrevious).toHaveBeenCalledTimes(1)
  })

  it('no paging, or the read not showing data: no end lines and nothing asked', async () => {
    const plain = mountTable({ blocks: makeBlocks(10) })
    await settle()
    expect(plain.wrapper.text()).not.toMatch(/Loading more|Could not load more/)
    const p = paging({ next: 'failed' })
    const loading = mountTable({
      blocks: makeBlocks(10),
      paging: p.value,
      state: { kind: ref('loading'), slow: ref(false), updating: ref(false) },
    })
    await settle()
    await frames()
    expect(loading.wrapper.text()).not.toMatch(/Could not load more/)
    expect(p.loadNext).not.toHaveBeenCalled()
  })
})

// --- S0249: group header rows and the card layout (S-U2 U2-4; B.4; D7, board 3) -------------------------------

/** The specimen's blocks in three groups: #1-#3 Added (3), #4-#18 Changed (the page says 410), #19-#20 Removed (2). */
const groupOfTxn = (b: { n: number }) =>
  b.n <= 3
    ? { id: 'added', label: 'Added', count: 3 }
    : b.n <= 18
      ? { id: 'changed', label: 'Changed', count: 410 }
      : { id: 'removed', label: 'Removed', count: 2 }
const groupRows = (w: VueWrapper) => w.findAll('tr.ft-group')
const blockIdOf = (el: Element | null) => decodeURIComponent(el?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? '')

describe('S0249: group header rows', () => {
  it('draws a header row at the start of each group’s run, inside its first block’s rowgroup, never a stop', async () => {
    const { wrapper } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(20), total: 415 })
    await settle()
    const heads = groupRows(wrapper)
    // the view holds blocks from the first: Added's and Changed's headers are drawn (Removed's block is far below)
    expect(heads.map((h) => h.find('[role="rowheader"]').text())).toEqual([
      'Added · 3Added, 3 transactions',
      'Changed · 410Changed, 410 transactions',
    ])
    const first = heads[0]
    expect(first?.find('[aria-hidden="true"]').text()).toBe('Added · 3')
    expect(first?.find('.sr-only').text()).toBe('Added, 3 transactions')
    expect(first?.find('[role="rowheader"]').attributes('colspan')).toBe(String(SHOWN + 1))
    // the header row sits in block t0's <tbody>, before its lines; it takes no tabindex and no selection state
    expect(first?.element.parentElement?.id).toMatch(/-b-t0$/)
    expect(first?.element.nextElementSibling?.classList.contains('ft-line')).toBe(true)
    expect(first?.find('[tabindex]').exists()).toBe(false)
    expect(first?.attributes('tabindex')).toBeUndefined()
    expect(first?.attributes('aria-selected')).toBeUndefined()
    expect(tabStops(wrapper)).toHaveLength(1)
  })

  it('numbers the rows with the headers counted, without a gap', async () => {
    const { wrapper } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(5) })
    await settle()
    // header 1; Added 2; #1 3-4; #2 5-6; #3 7-8; Changed 9; #4 10-12 (three postings); #5 13-14
    const rows = wrapper.findAll('tbody:not([aria-hidden]) tr').map((r) => r.attributes('aria-rowindex'))
    expect(rows).toEqual(['2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14'])
  })

  it('↓ and ↑ across a group boundary skip the header; Home and End reach the first and last block', async () => {
    const { wrapper } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(20) })
    await settle()
    expect(groupRows(wrapper).length).toBeGreaterThan(0)
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    for (let i = 0; i < 3; i++) {
      key(active() as HTMLElement, { key: 'ArrowDown' })
      await settle()
    }
    // from #3 (Added's last) ↓ lands on #4, Changed's first, never on the "Changed" row
    expect(blockIdOf(active())).toBe('t3')
    expect(active()?.closest('tr')?.classList.contains('ft-group')).toBe(false)
    key(active() as HTMLElement, { key: 'ArrowUp' })
    await settle()
    expect(blockIdOf(active())).toBe('t2')
    key(active() as HTMLElement, { key: 'End' })
    await settle()
    expect(blockIdOf(active())).toBe('t19')
    key(active() as HTMLElement, { key: 'Home' })
    await settle()
    expect(blockIdOf(active())).toBe('t0')
    expect(tabStops(wrapper)).toHaveLength(1)
  })

  it('⇧↓ across groups selects both blocks; ⌘A selects every loaded block and no header; ⌘C copies blocks only', async () => {
    const { wrapper, copied } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(20) })
    await settle()
    expect(groupRows(wrapper).length).toBeGreaterThan(0)
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    for (let i = 0; i < 2; i++) {
      key(active() as HTMLElement, { key: 'ArrowDown' })
      await settle()
    }
    key(active() as HTMLElement, { key: ' ' })
    key(active() as HTMLElement, { key: 'ArrowDown', shiftKey: true })
    await settle()
    const selectedIds = () =>
      [...new Set(wrapper.findAll('tr[aria-selected="true"]').map((r) => blockIdOf(r.element)))].sort()
    expect(selectedIds()).toEqual(['t2', 't3'])
    expect(groupRows(wrapper).some((r) => r.attributes('aria-selected') !== undefined)).toBe(false)
    key(active() as HTMLElement, { key: 'a', metaKey: true })
    await settle()
    expect(groupRows(wrapper).some((r) => r.attributes('aria-selected') !== undefined)).toBe(false)
    key(active() as HTMLElement, { key: 'c', metaKey: true })
    await settle()
    expect(copied[0]).not.toMatch(/Added|Changed|Removed/)
  })

  it('a press on a header row activates, selects and opens nothing', async () => {
    const opened: number[] = []
    const { wrapper } = mountTable({
      groupOf: groupOfTxn,
      blocks: makeBlocks(20),
      onOpen: (b: { n: number }) => opened.push(b.n),
    })
    await settle()
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    const changed = groupRows(wrapper)[1]?.find('[role="rowheader"]').element as HTMLElement
    changed.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
    changed.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    changed.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
    await settle()
    expect(blockIdOf(tabStops(wrapper)[0]?.element ?? null)).toBe('t1')
    expect(wrapper.find('tr[aria-selected="true"]').exists()).toBe(false)
    expect(opened).toEqual([])
  })

  it('a group emptied by the data loses its header; the focused row’s focus goes to the neighbour (S0224)', async () => {
    const { wrapper, base } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(5) })
    await settle()
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    // the data read again with #1-#3 (all of Added) gone: the "Added" row goes, #4 (Changed) holds focus
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(5).filter((b) => b.block.n > 3) } })
    await settle()
    expect(groupRows(wrapper).map((h) => h.find('[aria-hidden="true"]').text())).toEqual(['Changed · 410'])
    expect(blockIdOf(active())).toBe('t3')
    expect(groupRows(wrapper)[0]?.element.parentElement?.id).toMatch(/-b-t3$/)
  })

  it('a block that becomes its group’s first (the one above left) gets the header, and the row numbers follow', async () => {
    const { wrapper, base } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(6) })
    await settle()
    await wrapper.setProps({ tableProps: { ...base, blocks: makeBlocks(6).filter((b) => b.id !== 't3') } })
    await settle()
    expect(groupRows(wrapper)[1]?.element.parentElement?.id).toMatch(/-b-t4$/)
    const rows = wrapper.findAll('tbody:not([aria-hidden]) tr').map((r) => Number(r.attributes('aria-rowindex')))
    expect(rows).toEqual(rows.map((_, i) => i + 2))
  })

  it('P3: with groups, ↓ redraws only the block it leaves and the block it reaches', async () => {
    const { wrapper, renders } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(20) })
    await settle()
    expect(groupRows(wrapper).length).toBeGreaterThan(0)
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    for (let i = 0; i < 2; i++) {
      key(active() as HTMLElement, { key: 'ArrowDown' })
      await settle()
    }
    renders.length = 0
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect([...new Set(renders)].sort()).toEqual(['t2', 't3'])
  })

  it('cell mode finds its cell by line with a header row above it', async () => {
    const { wrapper } = mountTable({ groupOf: groupOfTxn, blocks: makeBlocks(5), mode: 'cell' })
    await settle()
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    // from the checkbox column → to Account (a line column), ↓ to the block's second line
    for (const k of ['ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowDown']) {
      key(active() as HTMLElement, { key: k })
      await settle()
    }
    const row = active()?.closest('tr')
    expect([...(row?.parentElement?.querySelectorAll(':scope > tr.ft-line') ?? [])].indexOf(row as Element)).toBe(1)
    expect(blockIdOf(active())).toBe('t0')
  })

  it('must not pass: a group id in two runs throws in development and tests', () => {
    const split = (b: { n: number }) =>
      b.n === 2 ? { id: 'changed', label: 'Changed', count: 1 } : { id: 'added', label: 'Added', count: 4 }
    expect(() => mountTable({ groupOf: split, blocks: makeBlocks(4) })).toThrow(/DataTable: the group "added"/)
  })
})

describe('S0249: the card layout under a width (D7, EP-31, board 3)', () => {
  // the table reads its region's width with the scrollbar (`offsetWidth`); happy-dom lays nothing out: 1000 px here
  const savedWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetWidth')
  beforeAll(() => {
    Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
      configurable: true,
      get(this: HTMLElement) {
        return this.getAttribute('role') === 'region' ? 1000 : 0
      },
    })
  })
  afterAll(() => {
    if (savedWidth) Object.defineProperty(HTMLElement.prototype, 'offsetWidth', savedWidth)
  })
  const CARDS = {
    below: 2000, // the test region is 1000 px wide: cards
    lines: [{ columns: ['date', 'payee'], meta: true }, { columns: ['narration', 'account', 'amount'] }],
  }
  const items = (runs: string[]) => (b: { n: number }) => [
    { label: 'Details', keys: { key: 'o', alt: true }, run: () => runs.push(`details ${String(b.n)}`) },
  ]
  const cards = (w: VueWrapper) => w.findAll('tbody:not([aria-hidden]) td.ft-card')

  it('under the width: one card per block in one gridcell, with its checkbox and ⋯ always drawn; no header row', async () => {
    const { wrapper } = mountTable({
      cards: CARDS,
      blocks: makeBlocks(20),
      gridLines: 'rows',
      rowMenu: items([]),
      rowLabel: (b: { payee: string }) => b.payee,
    })
    await settle()
    const drawn = cards(wrapper)
    expect(drawn.length).toBe(bodies(wrapper).length)
    expect(wrapper.find('thead').exists()).toBe(false)
    expect(wrapper.find('table').attributes('aria-colcount')).toBe('1')
    for (const card of drawn) {
      expect(card.attributes('role')).toBe('gridcell')
      expect(card.find('.ft-cell-select').exists()).toBe(true)
      const dots = card.find('.ft-row-actions')
      expect(dots.find('button[aria-haspopup="menu"]').exists()).toBe(true)
      // always drawn: never left to a hover (EP-31)
      expect(dots.classes().join(' ')).not.toMatch(/invisible/)
    }
    // the card's lines: the first is the meta line, in the page's order; then the body line
    const first = drawn[0]
    expect(first?.find('.ft-card-meta').text()).toContain('2026-11-01')
    expect(first?.find('.ft-card-meta').text()).toContain('Market Hall')
    expect(first?.text()).toContain('Expenses:Food:Groceries')
    expect(tabStops(wrapper)).toHaveLength(1)
    expect(tabStops(wrapper)[0]?.element.classList.contains('ft-card')).toBe(true)
  })

  it('over the width: the table as before, no card', async () => {
    const { wrapper } = mountTable({ cards: { ...CARDS, below: 500 }, blocks: makeBlocks(20) })
    await settle()
    expect(cards(wrapper)).toHaveLength(0)
    expect(wrapper.find('thead').exists()).toBe(true)
  })

  it('a region not laid out yet (width 0) stays a table, whatever the limit (verifier F3)', async () => {
    const stub = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetWidth')
    Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, get: () => 0 })
    try {
      const { wrapper } = mountTable({ cards: CARDS, blocks: makeBlocks(20) })
      await settle()
      expect(cards(wrapper)).toHaveLength(0)
      expect(wrapper.find('thead').exists()).toBe(true)
    } finally {
      if (stub) Object.defineProperty(HTMLElement.prototype, 'offsetWidth', stub)
    }
  })

  it('the keys in card mode: ↓, Space selects, Enter opens, `.` opens the menu; ↑ on the first card reaches no header', async () => {
    const runs: string[] = []
    const opened: number[] = []
    const { wrapper } = mountTable({
      cards: CARDS,
      blocks: makeBlocks(20),
      rowMenu: items(runs),
      onOpen: (b: { n: number }) => opened.push(b.n),
      sort: { key: 'date', direction: 'asc' },
      onSort: () => undefined,
    })
    await settle()
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    key(active() as HTMLElement, { key: 'ArrowUp' })
    await settle()
    expect(blockIdOf(active())).toBe('t0')
    expect(active()?.classList.contains('ft-card')).toBe(true)
    key(active() as HTMLElement, { key: 'ArrowDown' })
    await settle()
    expect(blockIdOf(active())).toBe('t1')
    key(active() as HTMLElement, { key: ' ' })
    await settle()
    expect(blockIdOf(wrapper.find('tr[aria-selected="true"]').element)).toBe('t1')
    key(active() as HTMLElement, { key: 'Enter' })
    expect(opened).toEqual([2])
    key(active() as HTMLElement, { key: 'F10', shiftKey: true })
    await settle()
    expect(document.querySelector('[role="menu"]')?.textContent).toContain('Details')
  })

  it('a press on a card’s checkbox toggles its selection; a press on the card makes it active', async () => {
    const { wrapper } = mountTable({ cards: CARDS, blocks: makeBlocks(20) })
    await settle()
    const second = cards(wrapper)[1]
    await second?.find('.ft-cell-select').trigger('click')
    await settle()
    expect(blockIdOf(wrapper.find('tr[aria-selected="true"]').element)).toBe('t1')
    await cards(wrapper)[2]?.trigger('click')
    await settle()
    expect(blockIdOf(tabStops(wrapper)[0]?.element ?? null)).toBe('t2')
  })

  // BL-0427 (S0249 verifier F1; S0252): one row per card, numbered from 1; the fifth card is row 5, never "row 11"
  it('[BL-0427] the cards are rows 1, 2, 3… whatever each block’s line count', async () => {
    const { wrapper } = mountTable({ cards: CARDS, blocks: makeBlocks(20) })
    await settle()
    const rows = cards(wrapper).map((c) => Number(c.element.closest('tr')?.getAttribute('aria-rowindex')))
    expect(rows.slice(0, 5)).toEqual([1, 2, 3, 4, 5])
  })

  it('group headers are drawn in card mode too, and never a stop', async () => {
    const { wrapper } = mountTable({ cards: CARDS, groupOf: groupOfTxn, blocks: makeBlocks(20) })
    await settle()
    expect(groupRows(wrapper)[0]?.find('[role="rowheader"]').attributes('colspan')).toBe('1')
    expect(groupRows(wrapper)[0]?.find('[tabindex]').exists()).toBe(false)
  })

  it('a column the column menu hides is left off the card', async () => {
    const hidden = COLUMNS.map((c) => (c.id === 'payee' ? { ...c, hidden: true } : c))
    const { wrapper } = mountTable({ cards: CARDS, columns: hidden, blocks: makeBlocks(3) })
    await settle()
    expect(cards(wrapper)[0]?.text()).not.toContain('Market Hall')
  })

  it('the loading skeleton has one cell per row in card mode', async () => {
    const { wrapper } = mountTable({ cards: CARDS, state: stateOf('loading') })
    await settle()
    const row = wrapper.find('tbody[aria-hidden="true"] tr')
    expect(row.findAll('td')).toHaveLength(1)
  })

  it('switching layouts keeps the active row and its focus, and closes an open ⋯ menu with focus back on the row', async () => {
    const { wrapper, base } = mountTable({ cards: { ...CARDS, below: 500 }, rowMenu: items([]) })
    await settle()
    ;(tabStops(wrapper)[0]?.element as HTMLElement).focus()
    for (let i = 0; i < 2; i++) {
      key(active() as HTMLElement, { key: 'ArrowDown' })
      await settle()
    }
    // the width the table measures is under the new limit (a window narrowed, a phone turned)
    await wrapper.setProps({ tableProps: { ...base, cards: CARDS } })
    await settle()
    expect(active()?.classList.contains('ft-card')).toBe(true)
    expect(blockIdOf(active())).toBe('t2')
    key(active() as HTMLElement, { key: 'F10', shiftKey: true })
    await settle()
    expect(document.querySelector('[role="menu"]')).not.toBeNull()
    await wrapper.setProps({ tableProps: { ...base, cards: { ...CARDS, below: 500 } } })
    await settle()
    expect(document.querySelector('[role="menu"]')).toBeNull()
    expect(active()?.classList.contains('ft-card')).toBe(false)
    expect(blockIdOf(active())).toBe('t2')
    expect(tabStops(wrapper)).toHaveLength(1)
  })

  it('must not pass: a card line naming an unknown column, or cards on a cell-mode table, throw in development', () => {
    expect(() => mountTable({ cards: { below: 2000, lines: [{ columns: ['whom'] }] } })).toThrow(
      /DataTable: a card line names the column "whom"/,
    )
    expect(() => mountTable({ cards: CARDS, mode: 'cell' })).toThrow(/DataTable: the card layout is for row mode only/)
  })
})
