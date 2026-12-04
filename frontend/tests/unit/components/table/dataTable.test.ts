// [INV-33] [L9-15] The DataTable in row mode, mounted (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.13): one
// `<tbody>` per block with the block's cells spanning its lines; one Tab stop; the active row kept by id across new
// data and, when its id is gone, moved to the neighbour row (S0224, below); the keys it uses marked handled and the
// shell's left alone; a selection cleared when the read changes (T2); ⌘C through the port, its toast exactly what was
// written (T3); a block mutated in place throws (O3); and P3: a key press redraws no other block.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type DefineComponent } from 'vue'

import { COLUMNS, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import DataTableBlock from '../../../../src/components/app/table/DataTableBlock.vue'
import { createKeyRegistry, provideKeyGroups, type KeyRegistry } from '../../../../src/components/app/keyGroups'
import { RENDER_PROBE } from '../../../../src/components/app/table/probe'
import { provideTablePort, type TablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'

// The port's injection key is private to its module; a test provides it the way the app does, from a host component.
// The block component is generic; the test reads two of its props.
const Block = DataTableBlock as unknown as DefineComponent<{ focused: boolean; entry: { id: string } }>

const NOUN = { one: 'transaction', other: 'transactions' }

interface Mounted {
  wrapper: VueWrapper
  /** The table's props as mounted, for `setProps({ tableProps: { ...base, … } })`. */
  base: Record<string, unknown>
  copied: string[]
  renders: string[]
}

function mountTable(
  props: Record<string, unknown> = {},
  port: Partial<TablePort> = {},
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
      provideTablePort({
        copy: (text) => {
          copied.push(text)
          return Promise.resolve(true)
        },
        apple: true,
        ...port,
      })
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
    expect(cell.attributes('colspan')).toBe(String(COLUMNS.length))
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
    { label: 'Details', keys: { key: 'o' }, run: () => runs.push(`details ${String(b.n)}`) },
    { label: 'Delete', run: () => runs.push(`delete ${String(b.n)}`) },
  ]
  const menu = () => document.querySelector('[role="menu"]')
  it('draws a ⋯ for each block, named for its row, in a zero-width last column no Tab reaches', async () => {
    const { wrapper } = mountTable({ rowMenu: items([]), rowLabel: (b: { payee: string }) => b.payee })
    await settle()
    const buttons = wrapper.findAll('button[aria-haspopup="menu"]')
    expect(buttons.length).toBe(bodies(wrapper).length)
    expect(buttons[0]?.attributes('aria-label')).toBe('Actions for Market Hall (.)')
    expect(buttons[0]?.attributes('tabindex')).toBe('-1')
    expect(wrapper.findAll('th').at(-1)?.text()).toBe('Actions')
    expect(wrapper.find('table').attributes('aria-colcount')).toBe(String(COLUMNS.length + 2))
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
    expect(key(active() as HTMLElement, { key: '.' }).defaultPrevented).toBe(true)
    await settle()
    expect(menu()?.textContent).toContain('Details')
    expect(menu()?.textContent).toContain('o')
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
    key(cell, { key: '.' })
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
    key(cell, { key: '.' })
    await settle()
    await wrapper.setProps({ tableProps: { ...base, rowMenu: items([]), blocks: makeBlocks(20) } })
    await settle()
    expect(menu()).not.toBeNull()
  })
  it('must not pass: a table with no row menu takes neither `.` nor a right-click, and draws no ⋯', async () => {
    const { wrapper } = mountTable()
    await settle()
    expect(wrapper.find('button[aria-haspopup="menu"]').exists()).toBe(false)
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: '.' }).defaultPrevented).toBe(false)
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
        key: { key: 'o' },
        label: 'Open the details',
        run: (c: { block: { n: number } | null }) => seen.push(String(c.block?.n)),
      },
    ]
    const { wrapper } = mountTable({ keys }, {}, shellRegistry())
    await settle()
    const cell = tabStops(wrapper)[0]?.element as HTMLElement
    cell.focus()
    expect(key(cell, { key: 'o' }).defaultPrevented).toBe(true)
    expect(seen).toEqual(['1'])
    const field = document.createElement('input')
    wrapper.find('td').element.append(field)
    expect(key(field, { key: 'o' }).defaultPrevented).toBe(false)
    expect(seen).toEqual(['1'])
  })
  it('lists the table’s keys and the page’s while the table is mounted', async () => {
    const registry = shellRegistry()
    const keys = [{ key: { key: 'o' }, label: 'Open the details', run: () => undefined }]
    const { wrapper } = mountTable({ keys, rowMenu: () => [], onOpen: () => undefined }, {}, registry)
    await settle()
    const group = registry.groups.value.find((g) => g.name === 'This table')
    const rows = Object.fromEntries((group?.rows ?? []).map((r) => [r.what, r.keys]))
    expect(rows['Previous or next row']).toBe('↑ ↓')
    expect(rows['Select or clear the row']).toBe('Space')
    expect(rows['Select all loaded rows']).toBe('⌘A')
    expect(rows['Open the row’s menu']).toBe('. ⇧F10')
    expect(rows['Open the row']).toBe('Enter')
    expect(rows['Open the details']).toBe('o')
    expect(rows['Go to the filter bar']).toBeUndefined() // no filter bar on this page
    wrapper.unmount()
    expect(registry.groups.value.map((g) => g.name)).toEqual(['Go to'])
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
    key(active() as HTMLElement, { key: '.' })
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
    key(active() as HTMLElement, { key: '.' })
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
