// [INV-33] [L9-15] The DataTable in row mode, mounted (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.13): one
// `<tbody>` per block with the block's cells spanning its lines; one Tab stop; the active row kept by id across new
// data and cleared (with no focus move) when its id is gone; the keys it uses marked handled and the shell's left
// alone; a selection cleared when the read changes (T2); ⌘C through the port, its toast exactly what was written (T3);
// a block mutated in place throws (O3); and P3: a key press redraws no other block.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type DefineComponent } from 'vue'

import { COLUMNS, makeBlocks } from '../../../../src/app/gallery/tableSpecimen'
import DataTable from '../../../../src/components/app/table/DataTable.vue'
import DataTableBlock from '../../../../src/components/app/table/DataTableBlock.vue'
import { RENDER_PROBE } from '../../../../src/components/app/table/probe'
import { provideTablePort, type TablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'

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

function mountTable(props: Record<string, unknown> = {}, port: Partial<TablePort> = {}): Mounted {
  const copied: string[] = []
  const renders: string[] = []
  const Host = defineComponent({
    props: { tableProps: { type: Object, required: true } },
    setup(hostProps) {
      provideTablePort({
        copy: (text) => {
          copied.push(text)
          return Promise.resolve(true)
        },
        apple: true,
        ...port,
      })
      // A generic component's props through `h`: the test passes them whole, as a page's template would.
      return () => h(DataTable as never, hostProps.tableProps)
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
    global: { provide: { [RENDER_PROBE as symbol]: (id: string) => renders.push(id) } },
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

  it('a gone id clears the position and moves no focus (the neighbour rule is S0224’s)', async () => {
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
    expect(tabStops(wrapper)[0]?.element.closest('tbody')?.textContent).toContain('2026-11-01')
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
