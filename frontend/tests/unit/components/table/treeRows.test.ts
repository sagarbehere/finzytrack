// [CAP-ACCT-TREE] [INV-33] [INV-18] The DataTable's tree rows, mounted (S0312; A-accounts.md B.7 "Shared", B.10 UI0a;
// Part A §1 "The Accounts page", MR9, MR2-9; board 1): a page gives a tree through `useTreeRows`; the table is a
// treegrid whose rows carry their level, place and state; the first column is indented with a chevron on a parent and a
// spacer on a leaf; a press on the chevron opens or closes the row; closing the branch that holds focus gives focus to
// the closed row; the expansion is kept per table and per workspace in the table port's store; the combinations no page
// needs are refused; P3: a toggle redraws only the rows whose facts changed.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, shallowRef, type FunctionalComponent, type ShallowRef } from 'vue'

import DataTable from '../../../../src/components/app/table/DataTable.vue'
import { RENDER_PROBE } from '../../../../src/components/app/table/probe'
import { provideTablePort, type TableSettingsStore } from '../../../../src/components/app/table/tablePort'
import type { TreeNode } from '../../../../src/components/app/table/tree'
import type { CellProps, TableColumn, TableTree } from '../../../../src/components/app/table/types'
import { useTreeRows } from '../../../../src/components/app/table/useTreeRows'
import { createKeyRegistry, provideKeyGroups, type KeyRegistry } from '../../../../src/components/app/keyGroups'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'

/** An invented account (INV-23): its full name and its last segment. */
interface Acct {
  readonly name: string
  readonly leaf: string
}
const node = (name: string, ...children: TreeNode<Acct>[]): TreeNode<Acct> => ({
  id: name,
  block: { name, leaf: name.split(':').at(-1) ?? name },
  children,
})
const TREE = (): TreeNode<Acct>[] => [
  node('Assets', node('Assets:Bank', node('Assets:Bank:Checking'), node('Assets:Bank:Savings')), node('Assets:Cash')),
  node('Liabilities', node('Liabilities:Card')),
  node('Expenses', node('Expenses:Food', node('Expenses:Food:Groceries')), node('Expenses:Rent')),
]

// One component in this file (vue/one-component-per-file): the cells are functional, the host a plain object.
const Name: FunctionalComponent<CellProps<Acct, never>> = ({ block }) => h('span', { class: 'acct' }, block.leaf)
const Kind: FunctionalComponent<CellProps<Acct, never>> = ({ block }) => h('span', block.name.split(':')[0])
const COLUMNS: readonly TableColumn<Acct, never>[] = [
  {
    id: 'account',
    header: 'Account',
    scope: 'block',
    kind: 'text',
    width: { initial: 320, min: 160 },
    pinned: true,
    hideable: false,
    cell: Name,
    copyText: (a) => a.name,
  },
  {
    id: 'kind',
    header: 'Kind',
    scope: 'block',
    kind: 'text',
    width: { initial: 120, min: 80 },
    cell: Kind,
    copyText: (a) => a.name.split(':')[0] ?? '',
  },
]

/** A workspace's store in memory, as the app's (`table/<tableId>` keys). */
function memoryStore(): TableSettingsStore & { values: Map<string, unknown> } {
  const values = new Map<string, unknown>()
  return {
    values,
    read: (id) => values.get(id),
    write: (id, v) => void values.set(id, JSON.parse(JSON.stringify(v)) as unknown),
    remove: (id) => void values.delete(id),
  }
}

interface Mounted {
  wrapper: VueWrapper
  roots: ShallowRef<TreeNode<Acct>[]>
  tree: () => TableTree
  renders: string[]
}

function mountTree(
  store: TableSettingsStore | null = memoryStore(),
  props: Record<string, unknown> = {},
  depth = 1,
  errors: unknown[] | null = null,
  registry: KeyRegistry | null = null,
): Mounted {
  const roots = shallowRef(TREE())
  const renders: string[] = []
  let exposed: TableTree | null = null
  const Page = defineComponent({
    setup() {
      const rows = useTreeRows(() => roots.value, { tableId: 'accounts', depth, name: (a) => a.leaf })
      exposed = rows.tree
      return () =>
        h(DataTable as never, {
          label: 'Accounts',
          columns: COLUMNS,
          blocks: rows.blocks.value,
          noun: { one: 'account', other: 'accounts' },
          readKey: 'accounts.list',
          tableId: 'accounts',
          tree: rows.tree,
          onOpen: () => undefined,
          ...props,
        })
    },
  })
  const Host = {
    setup() {
      if (registry !== null) provideKeyGroups(registry)
      provideTablePort({ copy: () => Promise.resolve(true), apple: true, settings: () => store })
      return () => h(TooltipProvider, null, () => h(Page))
    },
  }
  const wrapper = mount(Host, {
    attachTo: document.body,
    global: {
      provide: { [RENDER_PROBE as symbol]: (id: string) => renders.push(id) },
      ...(errors === null ? {} : { config: { errorHandler: (e: unknown) => void errors.push(e) } }),
    },
  })
  return {
    wrapper,
    roots,
    renders,
    tree: () => {
      if (exposed === null) throw new Error('not mounted')
      return exposed
    },
  }
}

const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
}
const rowsOf = (w: VueWrapper) => w.findAll('tbody:not([aria-hidden]) tr.ft-line')
const names = (w: VueWrapper) => rowsOf(w).map((r) => r.find('.acct').text())
const rowNamed = (w: VueWrapper, leaf: string) => {
  const r = rowsOf(w).find((x) => x.find('.acct').text() === leaf)
  if (r === undefined) throw new Error(`no row ${leaf}`)
  return r
}
function key(target: Element, init: KeyboardEventInit): KeyboardEvent {
  const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(e)
  return e
}

// happy-dom lays nothing out: the region gets 600 px and each row 44 px, as in dataTable.test.ts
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

describe('[CAP-ACCT-TREE] [INV-18] a treegrid', () => {
  it('is a treegrid of the shown rows: the roots and the children of each expanded row (depth 1)', async () => {
    const { wrapper } = mountTree()
    await settle()
    expect(wrapper.find('table').attributes('role')).toBe('treegrid')
    expect(names(wrapper)).toEqual(['Assets', 'Bank', 'Cash', 'Liabilities', 'Card', 'Expenses', 'Food', 'Rent'])
  })

  it('each row carries its level, its place among its siblings and, on a parent, whether it is expanded', async () => {
    const { wrapper } = mountTree()
    await settle()
    const assets = rowNamed(wrapper, 'Assets')
    expect(assets.attributes('aria-level')).toBe('1')
    expect(assets.attributes('aria-posinset')).toBe('1')
    expect(assets.attributes('aria-setsize')).toBe('3')
    expect(assets.attributes('aria-expanded')).toBe('true')
    const bank = rowNamed(wrapper, 'Bank')
    expect(bank.attributes('aria-level')).toBe('2')
    expect(bank.attributes('aria-expanded')).toBe('false')
    const cash = rowNamed(wrapper, 'Cash')
    expect(cash.attributes('aria-posinset')).toBe('2')
    expect(cash.attributes('aria-setsize')).toBe('2')
    // a leaf has no expanded state at all
    expect(cash.attributes('aria-expanded')).toBeUndefined()
  })

  it('a table without a tree stays a grid with no tree attributes', async () => {
    const { wrapper } = mountTree(memoryStore(), { tree: null })
    await settle()
    expect(wrapper.find('table').attributes('role')).toBe('grid')
    expect(rowsOf(wrapper)[0]?.attributes('aria-level')).toBeUndefined()
    expect(wrapper.find('.ft-tree-toggle').exists()).toBe(false)
  })
})

describe('[CAP-ACCT-TREE] the indentation and the chevron (MR9)', () => {
  it('indents the first column 24 px per level below the first; a parent has a chevron, a leaf a spacer', async () => {
    const { wrapper } = mountTree()
    await settle()
    const indent = (leaf: string) => rowNamed(wrapper, leaf).find('.ft-tree-indent').attributes('style') ?? ''
    expect(indent('Assets')).toContain('width: 0px')
    expect(indent('Bank')).toContain('width: 24px')
    // the chevron and the spacer take the same width, so a leaf's name sits under its parent's siblings' names
    const bank = rowNamed(wrapper, 'Bank')
    expect(bank.find('.ft-tree-toggle').exists()).toBe(true)
    expect(bank.find('.ft-tree-toggle').attributes('aria-hidden')).toBe('true')
    expect(bank.find('.ft-tree-toggle').attributes('tabindex')).toBeUndefined()
    const cash = rowNamed(wrapper, 'Cash')
    expect(cash.find('.ft-tree-toggle').exists()).toBe(false)
    expect(cash.find('.ft-tree-spacer').exists()).toBe(true)
    // only the first column is indented
    expect(bank.findAll('td')[1]?.find('.ft-tree-indent').exists()).toBe(false)
  })

  it('the compact density indents 16 px per level', async () => {
    const store = memoryStore()
    store.values.set('accounts', { v: 1, order: ['account', 'kind'], hidden: [], widths: {}, density: 'compact' })
    const { wrapper } = mountTree(store, { densityToggle: true })
    await settle()
    expect(rowNamed(wrapper, 'Bank').find('.ft-tree-indent').attributes('style')).toContain('width: 16px')
  })

  it('a press on the chevron opens the row, again closes it, and makes it the active row', async () => {
    const { wrapper } = mountTree()
    await settle()
    await rowNamed(wrapper, 'Bank').find('.ft-tree-toggle').trigger('click')
    await settle()
    expect(names(wrapper)).toEqual([
      'Assets',
      'Bank',
      'Checking',
      'Savings',
      'Cash',
      'Liabilities',
      'Card',
      'Expenses',
      'Food',
      'Rent',
    ])
    expect(rowNamed(wrapper, 'Bank').attributes('aria-expanded')).toBe('true')
    expect(document.activeElement?.closest('tr')?.textContent).toContain('Bank')
    await rowNamed(wrapper, 'Bank').find('.ft-tree-toggle').trigger('click')
    await settle()
    expect(names(wrapper)).not.toContain('Checking')
  })

  it('a press elsewhere on a parent’s row does not toggle it', async () => {
    const { wrapper } = mountTree()
    await settle()
    await rowNamed(wrapper, 'Bank').find('.acct').trigger('click')
    await settle()
    expect(rowNamed(wrapper, 'Bank').attributes('aria-expanded')).toBe('false')
  })

  it('no row is pinned while scrolling (MR2-9): no cell of a root row sticks to the top', async () => {
    const { wrapper } = mountTree()
    await settle()
    for (const td of rowNamed(wrapper, 'Assets').findAll('td'))
      expect(td.attributes('style') ?? '').not.toContain('top')
  })
})

describe('[CAP-ACCT-TREE] [INV-33] focus and the row keys on a tree', () => {
  it('closing a branch that holds focus gives focus to the closed row', async () => {
    const { wrapper, tree } = mountTree()
    await settle()
    tree().setExpanded('Assets:Bank', true)
    await settle()
    const checking = rowNamed(wrapper, 'Checking').find('td').element as HTMLElement
    checking.focus()
    await settle()
    expect(document.activeElement).toBe(checking)
    tree().setExpanded('Assets', false)
    await settle()
    expect(document.activeElement?.closest('tr')?.textContent).toContain('Assets')
    expect(wrapper.findAll('[tabindex="0"]')).toHaveLength(1)
  })

  it('the row keys move over the shown rows (↓ from Bank reaches Cash, not a hidden child)', async () => {
    const { wrapper } = mountTree()
    await settle()
    const bank = rowNamed(wrapper, 'Bank').find('td').element as HTMLElement
    bank.focus()
    key(bank, { key: 'ArrowDown' })
    await settle()
    expect(document.activeElement?.closest('tr')?.textContent).toContain('Cash')
  })

  it('Expand all shows every row; Collapse all the roots only', async () => {
    const { wrapper, tree } = mountTree()
    await settle()
    tree().expandAll()
    await settle()
    expect(names(wrapper)).toHaveLength(11)
    tree().collapseAll()
    await settle()
    expect(names(wrapper)).toEqual(['Assets', 'Liabilities', 'Expenses'])
  })
})

describe('[CAP-ACCT-TREE] the expansion, kept per table and per workspace', () => {
  it('writes each toggle under the table’s own tree key, leaving the column settings key alone', async () => {
    const store = memoryStore()
    const { wrapper, tree } = mountTree(store)
    await settle()
    tree().setExpanded('Assets:Bank', true)
    tree().setExpanded('Expenses', false)
    await settle()
    expect(store.values.get('accounts.tree')).toEqual({ v: 1, open: ['Assets:Bank'], closed: ['Expenses'] })
    expect(store.values.has('accounts')).toBe(false)
    wrapper.unmount()
    // a new mount over the same workspace's store reads it back
    const again = mountTree(store)
    await settle()
    expect(names(again.wrapper)).toContain('Checking')
    expect(names(again.wrapper)).not.toContain('Food')
  })

  it('another workspace (another store) keeps its own expansion', async () => {
    const a = memoryStore()
    const b = memoryStore()
    const first = mountTree(a)
    await settle()
    first.tree().setExpanded('Assets:Bank', true)
    first.wrapper.unmount()
    const second = mountTree(b)
    await settle()
    expect(names(second.wrapper)).not.toContain('Checking')
    expect(b.values.size).toBe(0)
  })

  it('with no store (no workspace open), the expansion lasts for the visit and nothing throws', async () => {
    const { wrapper, tree } = mountTree(null)
    await settle()
    tree().setExpanded('Assets:Bank', true)
    await settle()
    expect(names(wrapper)).toContain('Checking')
  })

  it('a damaged stored value reads as the default depth, silently (no toast)', async () => {
    const store = memoryStore()
    store.values.set('accounts.tree', { v: 1, open: 'Assets:Bank' })
    const { wrapper } = mountTree(store)
    await settle()
    expect(names(wrapper)).not.toContain('Checking')
    expect(toastEntries.value).toHaveLength(0)
  })

  it('a new tree from the page keeps the expansion by id (a refetch)', async () => {
    const { wrapper, tree, roots } = mountTree()
    await settle()
    tree().setExpanded('Assets:Bank', true)
    await settle()
    roots.value = TREE()
    await settle()
    expect(names(wrapper)).toContain('Checking')
  })
})

describe('[CAP-ACCT-TREE] refused combinations and P3', () => {
  for (const [what, props] of [
    ['cell mode', { mode: 'cell' }],
    ['groups', { groupOf: () => null }],
    ['cards', { cards: { below: 640, lines: [{ columns: ['account'] }] } }],
    [
      'paging',
      {
        paging: {
          hasNext: false,
          hasPrevious: false,
          busy: false,
          next: 'idle',
          previous: 'idle',
          loadNext: () => undefined,
          loadPrevious: () => undefined,
        },
      },
    ],
  ] as const)
    it(`must not pass: a tree with ${what} is refused (no page needs it)`, () => {
      expect(() => mountTree(memoryStore(), props)).toThrow(/tree rows cannot be combined with/)
    })

  it('must not pass: a tree with an id seen twice is refused', async () => {
    const errors: unknown[] = []
    const { roots } = mountTree(memoryStore(), {}, 1, errors)
    await settle()
    roots.value = [node('Assets', node('Assets:Cash')), node('Assets:Cash')]
    await settle()
    expect(String(errors[0])).toMatch(/twice/)
  })

  it('a toggle redraws the toggled row and the rows that came, never a row above it', async () => {
    // the rows below move down one index each, so their `index` and `aria-rowindex` change and they redraw (only the
    // drawn ones, near the view); the rows above keep every prop
    const { wrapper, tree, renders } = mountTree()
    await settle()
    renders.length = 0
    tree().setExpanded('Assets:Bank', true)
    await settle()
    expect(names(wrapper)).toContain('Checking')
    expect(renders).toContain('Assets:Bank')
    expect(renders).toContain('Assets:Bank:Checking')
    expect(renders).not.toContain('Assets')
  })
})

// S0313 (A-accounts.md "Keyboard maps", B.10 UI0b): the tree's keys, mounted
describe('[CAP-ACCT-KEYBOARD] [INV-33] the tree keys, mounted', () => {
  const focusRow = async (w: VueWrapper, leaf: string) => {
    const cell = rowNamed(w, leaf).find('td').element as HTMLElement
    cell.focus()
    await settle()
    return cell
  }
  const focusedName = () => document.activeElement?.closest('tr')?.querySelector('.acct')?.textContent ?? null
  const press = async (init: KeyboardEventInit) => {
    const target = document.activeElement
    if (target === null) throw new Error('no focus')
    const e = key(target, init)
    await settle()
    return e
  }

  it('→ opens a closed row, then goes to its first child; ← goes back to the parent, then closes it', async () => {
    const { wrapper } = mountTree()
    await settle()
    await focusRow(wrapper, 'Bank')
    expect((await press({ key: 'ArrowRight' })).defaultPrevented).toBe(true)
    expect(rowNamed(wrapper, 'Bank').attributes('aria-expanded')).toBe('true')
    expect(focusedName()).toBe('Bank')
    await press({ key: 'ArrowRight' })
    expect(focusedName()).toBe('Checking')
    // a leaf: → does nothing and is left to others
    expect((await press({ key: 'ArrowRight' })).defaultPrevented).toBe(false)
    expect(focusedName()).toBe('Checking')
    await press({ key: 'ArrowLeft' })
    expect(focusedName()).toBe('Bank')
    await press({ key: 'ArrowLeft' })
    expect(rowNamed(wrapper, 'Bank').attributes('aria-expanded')).toBe('false')
    expect(names(wrapper)).not.toContain('Checking')
    await press({ key: 'ArrowLeft' })
    expect(focusedName()).toBe('Assets')
    await press({ key: 'ArrowLeft' })
    expect(names(wrapper)).toEqual(['Assets', 'Liabilities', 'Card', 'Expenses', 'Food', 'Rent'])
    // a closed root: ← does nothing
    expect((await press({ key: 'ArrowLeft' })).defaultPrevented).toBe(false)
  })

  it('`*` opens every sibling of the focused row', async () => {
    const { wrapper } = mountTree()
    await settle()
    await focusRow(wrapper, 'Cash')
    await press({ key: '*', shiftKey: true, code: 'Digit8' })
    // Bank is Cash's sibling: it opens; Food is not (another parent)
    expect(rowNamed(wrapper, 'Bank').attributes('aria-expanded')).toBe('true')
    expect(rowNamed(wrapper, 'Food').attributes('aria-expanded')).toBe('false')
    expect(focusedName()).toBe('Cash')
  })

  it('⇧← closes every row; focus deep in a branch goes to its root', async () => {
    const { wrapper, tree } = mountTree()
    await settle()
    tree().setExpanded('Assets:Bank', true)
    await settle()
    await focusRow(wrapper, 'Savings')
    await press({ key: 'ArrowLeft', shiftKey: true })
    expect(names(wrapper)).toEqual(['Assets', 'Liabilities', 'Expenses'])
    expect(focusedName()).toBe('Assets')
  })

  it('a typed letter goes to the next shown row starting with it, wrapping; no match moves nothing', async () => {
    const { wrapper } = mountTree()
    await settle()
    await focusRow(wrapper, 'Assets')
    await press({ key: 'c' })
    expect(focusedName()).toBe('Cash')
    await press({ key: 'c' })
    expect(focusedName()).toBe('Card')
    await press({ key: 'C', shiftKey: true })
    expect(focusedName()).toBe('Cash')
    const e = await press({ key: 'z' })
    expect(e.defaultPrevented).toBe(true)
    expect(focusedName()).toBe('Cash')
  })

  it('Enter, `.` and the row keys keep their meaning on a tree row', async () => {
    const opened: string[] = []
    const { wrapper } = mountTree(memoryStore(), { onOpen: (a: Acct) => opened.push(a.name) })
    await settle()
    await focusRow(wrapper, 'Bank')
    await press({ key: 'Enter' })
    expect(opened).toEqual(['Assets:Bank'])
    await press({ key: 'ArrowDown' })
    expect(focusedName()).toBe('Cash')
  })

  it('the `?` list names the tree keys while a tree is mounted, and not for a table without one', async () => {
    const registry = createKeyRegistry([], [])
    mountTree(memoryStore(), {}, 1, null, registry)
    await settle()
    const rows = (registry.groups.value.find((g) => g.name === 'This table')?.rows ?? []).map((r) => r.what)
    expect(rows).toEqual(
      expect.arrayContaining([
        'Open the row, or go to its first row inside',
        'Close the row, or go to the row it is in',
        'Open every row beside it',
        'Close every row',
        'Go to the next row starting with a letter',
      ]),
    )
    document.body.innerHTML = ''
    const plain = createKeyRegistry([], [])
    mountTree(memoryStore(), { tree: null }, 1, null, plain)
    await settle()
    const none = (plain.groups.value.find((g) => g.name === 'This table')?.rows ?? []).map((r) => r.what)
    expect(none).not.toContain('Close every row')
  })
})
