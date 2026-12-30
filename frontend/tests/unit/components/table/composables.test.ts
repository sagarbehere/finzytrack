// [INV-12] [INV-33] The DataTable's composables at their seams (S1049, BL-1046): the split moved the table's behaviour out
// of `DataTable.vue` unchanged; these pin each composable's contract on its own, beside `dataTable.test.ts`, which
// still drives the whole table. The paging triggers (`endWanted`), the stale edit (`editStale`), the grip's one write
// (`useColumnResize`), the column menu's spoken refusals (`useColumnMenu`), the key precedence (`useTableKeys`) and the
// focus restore's order (`useTableFocus`).
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent, h, nextTick, ref, shallowRef } from 'vue'

import { COLUMNS, makeBlocks, type Posting, type Txn } from '../../../../src/app/gallery/tableSpecimen'
import type { RowState } from '../../../../src/components/app/table/gridKeys'
import { TABLE_DEFAULTS, type TableProps } from '../../../../src/components/app/table/props'
import { emptySelection, type Selection } from '../../../../src/components/app/table/selection'
import type { TableBlock, TableColumn, TablePaging } from '../../../../src/components/app/table/types'
import { editStale } from '../../../../src/components/app/table/useCellEdit'
import { useColumnMenu } from '../../../../src/components/app/table/useColumnMenu'
import { useColumnModel } from '../../../../src/components/app/table/useColumnModel'
import { useColumnResize } from '../../../../src/components/app/table/useColumnResize'
import { useCardLayout } from '../../../../src/components/app/table/useCardLayout'
import { useTableColumns } from '../../../../src/components/app/table/useTableColumns'
import { useTablePlace } from '../../../../src/components/app/table/useTablePlace'
import { useTableBlocks } from '../../../../src/components/app/table/useTableBlocks'
import { useTableCursor, type Editing } from '../../../../src/components/app/table/useTableCursor'
import { useTableFocus, type TableFocus } from '../../../../src/components/app/table/useTableFocus'
import { useTableKeys } from '../../../../src/components/app/table/useTableKeys'
import { endWanted } from '../../../../src/components/app/table/useTablePaging'
import { useTableSettings, type LiveTableSettings } from '../../../../src/components/app/table/useTableSettings'
import type { TableSelection } from '../../../../src/components/app/table/useTableSelection'
import type { TableVirtual } from '../../../../src/components/app/table/useTableVirtual'

afterEach(() => {
  document.body.innerHTML = ''
})

/** Runs `setup` inside a mounted component (the composables use its lifecycle), and gives back what it returns. */
function host<T>(setup: () => T): { value: T; unmount: () => void; errors: unknown[] } {
  let value: T | undefined
  const errors: unknown[] = []
  const C = defineComponent({
    setup() {
      value = setup()
      return () => h('div')
    },
  })
  const w = mount(C, { attachTo: document.body, global: { config: { errorHandler: (e) => void errors.push(e) } } })
  if (value === undefined) throw new Error('setup did not run')
  return {
    value,
    unmount: () => {
      w.unmount()
    },
    errors,
  }
}

const props = (over: Partial<TableProps<Txn, Posting>> = {}): TableProps<Txn, Posting> => ({
  ...TABLE_DEFAULTS,
  keys: [],
  saveActions: [],
  label: 'Transactions',
  columns: COLUMNS,
  blocks: makeBlocks(5),
  noun: { one: 'transaction', other: 'transactions' },
  readKey: 'r1',
  ...over,
})

describe('endWanted: when the table asks for another page (S0226, S1032)', () => {
  const paging = (over: Partial<TablePaging> = {}): TablePaging => ({
    hasNext: true,
    hasPrevious: true,
    busy: false,
    next: 'idle',
    previous: 'idle',
    loadNext: () => true,
    loadPrevious: () => undefined,
    ...over,
  })
  it('the next page when the last block in view is within the overscan (6) of the last loaded block', () => {
    expect(endWanted(paging(), 50, 93, 100)).toBe('next')
    expect(endWanted(paging(), 50, 99, 100)).toBe('next')
  })
  it('must not pass: one block further from the end asks for nothing', () => {
    expect(endWanted(paging(), 50, 92, 100)).toBeNull()
  })
  it('the previous page when the first block in view is within the overscan of the first', () => {
    expect(endWanted(paging(), 6, 40, 100)).toBe('previous')
    expect(endWanted(paging(), 7, 40, 100)).toBeNull()
  })
  it('the next end wins when both are near', () => {
    expect(endWanted(paging(), 0, 9, 10)).toBe('next')
  })
  it('must not pass: an end being read, a failed end (it waits for Try again) or no more pages asks for nothing', () => {
    expect(endWanted(paging({ next: 'loading', hasPrevious: false }), 0, 99, 100)).toBeNull()
    expect(endWanted(paging({ next: 'failed', hasPrevious: false }), 0, 99, 100)).toBeNull()
    expect(endWanted(paging({ hasNext: false, hasPrevious: false }), 0, 99, 100)).toBeNull()
    expect(endWanted(paging({ previous: 'failed', hasNext: false }), 0, 10, 100)).toBeNull()
  })
})

describe('editStale: an edit no longer names what the user started editing (S0237 V2, V3)', () => {
  const blocks = makeBlocks(3)
  const b1 = blocks[1] as TableBlock<Txn, Posting>
  const payee = COLUMNS.find((c) => c.id === 'payee') as TableColumn<Txn, Posting>
  const edit = (over: Partial<Editing> = {}): Editing => ({
    blockId: b1.id,
    line: 0,
    columnId: 'payee',
    start: b1.block.payee,
    selectAll: true,
    original: payee.editor?.value(b1.block, undefined) ?? '',
    scope: 'block',
    lineCount: b1.lines.length,
    ...over,
  })
  it('the same block, lines and value: the edit stands', () => {
    expect(editStale(edit(), blocks, COLUMNS)).toBe(false)
  })
  it('must not pass: its block left, its line count changed, its value changed, or its column no longer edits', () => {
    expect(editStale(edit(), [blocks[0] as TableBlock<Txn, Posting>], COLUMNS)).toBe(true)
    expect(editStale(edit({ lineCount: b1.lines.length + 1 }), blocks, COLUMNS)).toBe(true)
    expect(editStale(edit({ original: 'something else' }), blocks, COLUMNS)).toBe(true)
    expect(editStale(edit({ columnId: 'n' }), blocks, COLUMNS)).toBe(true)
  })
})

describe('useColumnResize: a drag shows live and is stored once (S0225)', () => {
  function setup(): { live: LiveTableSettings; grip: ReturnType<typeof useColumnResize>; unmount: () => void } {
    const h = host(() => {
      const live = useTableSettings(null, 'Transactions', () => COLUMNS, null)
      return { live, grip: useColumnResize(() => COLUMNS, live) }
    })
    return { ...h.value, unmount: h.unmount }
  }
  const grip = () => {
    const el = document.createElement('span')
    el.setPointerCapture = () => undefined
    document.body.append(el)
    return el
  }
  function press(el: HTMLElement, type: string, x: number, pointerId = 1): PointerEvent {
    const e = new PointerEvent(type, { clientX: x, pointerId, button: 0, bubbles: true, cancelable: true })
    Object.defineProperty(e, 'currentTarget', { value: el })
    return e
  }
  it('moves preview the width, the end stores it once', () => {
    const { live, grip: g } = setup()
    const commit = vi.spyOn(live, 'commit')
    const el = grip()
    g.down(press(el, 'pointerdown', 100), 'payee')
    expect(g.dragging.value).toBe('payee')
    g.move(press(el, 'pointermove', 140))
    expect(live.settings.value.widths['payee']).toBe(210)
    expect(commit).not.toHaveBeenCalled()
    g.end(press(el, 'pointerup', 140))
    expect(commit).toHaveBeenCalledTimes(1)
    expect(g.dragging.value).toBeNull()
  })
  it('must not pass: a second pointer during a drag moves and ends nothing (V3)', () => {
    const { live, grip: g } = setup()
    const commit = vi.spyOn(live, 'commit')
    const el = grip()
    g.down(press(el, 'pointerdown', 100, 1), 'payee')
    g.down(press(el, 'pointerdown', 300, 2), 'date')
    g.move(press(el, 'pointermove', 500, 2))
    g.end(press(el, 'pointerup', 500, 2))
    expect(g.dragging.value).toBe('payee')
    expect(live.settings.value.widths['payee']).toBeUndefined()
    expect(commit).not.toHaveBeenCalled()
  })
  it('a table unmounted mid-drag stores the width reached, once (V2)', () => {
    const { live, grip: g, unmount } = setup()
    const commit = vi.spyOn(live, 'commit')
    const el = grip()
    g.down(press(el, 'pointerdown', 100), 'payee')
    g.move(press(el, 'pointermove', 120))
    unmount()
    expect(commit).toHaveBeenCalledTimes(1)
  })
})

describe('useColumnMenu: every act is said, a refused one too (INV-33; S0225 Q2, R2-D33)', () => {
  function setup() {
    return host(() => {
      const live = useTableSettings(null, 'Transactions', () => COLUMNS, null)
      return { live, menu: useColumnMenu(() => COLUMNS, live) }
    }).value
  }
  it('a move says the new place; a move past the first place is refused and said', async () => {
    const { live, menu } = setup()
    const before = live.settings.value
    const first = live.settings.value.order.find((id) => COLUMNS.find((c) => c.id === id)?.pinned !== true) ?? ''
    menu.move(first, -1)
    await nextTick()
    expect(menu.status.value).toMatch(/is already first\.$/)
    expect(live.settings.value).toBe(before)
    menu.move('payee', 1)
    await nextTick()
    expect(menu.status.value).toMatch(/^Payee moved to place \d+ of \d+\.$/)
  })
  it('a pinned column cannot be moved; a column that cannot be resized says so', async () => {
    const { menu } = setup()
    menu.move('n', 1)
    await nextTick()
    expect(menu.status.value).toBe('# cannot be moved.')
    menu.resize('n', 1)
    await nextTick()
    expect(menu.status.value).toBe('# cannot be resized.')
  })
  it('a step past the narrowest is said with the width kept (R2-D33)', async () => {
    const { live, menu } = setup()
    for (let i = 0; i < 10; i++) menu.resize('payee', -1)
    await nextTick()
    expect(live.settings.value.widths['payee']).toBe(80)
    expect(menu.status.value).toBe('Payee is at its narrowest, 80 pixels.')
  })
})

describe('useTableKeys: the precedence of a key press (S1046, O4)', () => {
  function setup(over: Partial<TableProps<Txn, Posting>> = {}, cellText = false) {
    const seen: string[] = []
    const selected = shallowRef<Selection>({ ...emptySelection('r1'), ids: new Set(['t1']) } as Selection)
    const table = document.createElement('table')
    const cell = document.createElement('td')
    cell.tabIndex = 0
    cell.textContent = 'Market Hall'
    table.append(cell)
    document.body.append(table)
    const p = props({ selectable: true, ...over })
    const copied: string[] = []
    const keys = host(() => {
      const blocks = useTableBlocks(p)
      const live = useTableSettings(null, 'T', () => COLUMNS, null)
      const model = useColumnModel(
        () => COLUMNS,
        () => live.settings.value,
      )
      const cursor = useTableCursor(p, blocks.indexById, model)
      cursor.activeId.value = 't1'
      const selection = {
        selection: selected,
        setSelection: (s: Selection) => {
          seen.push('selection')
          selected.value = s
        },
      } as unknown as TableSelection
      const focus = {
        activate: (i: number) => {
          seen.push(`activate ${String(i)}`)
          return Promise.resolve()
        },
      } as unknown as TableFocus
      const keyState = (): RowState => ({
        active: 0,
        count: p.blocks.length,
        page: 1,
        selectable: true,
        hasSelection: true,
        canFilter: false,
        canOpen: false,
        canMenu: false,
        sortable: [],
        sorted: null,
        header: null,
        cell: null,
        tree: null,
      })
      return useTableKeys({
        props: p,
        apple: true,
        registry: null,
        copyText: (t) => {
          copied.push(t)
          return Promise.resolve(true)
        },
        copyColumns: () => COLUMNS,
        hasMenu: () => false,
        tableEl: () => table,
        cursor,
        blocks,
        selection,
        sort: { sortBy: () => undefined } as never,
        focus,
        menu: { openMenu: () => Promise.resolve() } as never,
        edit: { startEdit: () => undefined } as never,
        keyState,
      })
    }).value
    if (cellText) {
      const range = document.createRange()
      range.selectNodeContents(cell)
      window.getSelection()?.removeAllRanges()
      window.getSelection()?.addRange(range)
    }
    const press = (init: KeyboardEventInit, target: Element = cell) => {
      const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init })
      Object.defineProperty(e, 'target', { value: target })
      keys.onKeydown(e)
      return e
    }
    return { press, seen, selected, copied, keys }
  }
  afterEach(() => {
    window.getSelection()?.removeAllRanges()
  })
  it('the page takes Esc first when it says so: handled, the selection kept', () => {
    const escapeFirst = vi.fn(() => true)
    const { press, seen } = setup({ escapeFirst })
    expect(press({ key: 'Escape' }).defaultPrevented).toBe(true)
    expect(escapeFirst).toHaveBeenCalledTimes(1)
    expect(seen).toEqual([])
  })
  it('must not pass: a page that declines Esc leaves it to the table, which clears the selection', () => {
    const { press, seen } = setup({ escapeFirst: () => false })
    expect(press({ key: 'Escape' }).defaultPrevented).toBe(true)
    expect(seen).toEqual(['selection'])
  })
  it('must not pass: Esc while typing in a field never asks the page', () => {
    const escapeFirst = vi.fn(() => true)
    const { press } = setup({ escapeFirst })
    press({ key: 'Escape' }, document.createElement('input'))
    expect(escapeFirst).not.toHaveBeenCalled()
  })
  it('must not pass: Esc while composing (IME) never asks the page (verifier F3)', () => {
    const escapeFirst = vi.fn(() => true)
    const { press } = setup({ escapeFirst })
    press({ key: 'Escape', isComposing: true })
    press({ key: 'Process', keyCode: 229 })
    expect(escapeFirst).not.toHaveBeenCalled()
  })
  it('a press the key map uses is the table’s; a page key runs only for a press the map leaves', () => {
    const run = vi.fn()
    const { press, seen } = setup({ keys: [{ key: { key: 'o', alt: true }, label: 'Open', run }] })
    expect(press({ key: 'ArrowDown' }).defaultPrevented).toBe(true)
    expect(seen).toEqual(['activate 1'])
    expect(run).not.toHaveBeenCalled()
    expect(press({ key: 'ø', code: 'KeyO', altKey: true }).defaultPrevented).toBe(true)
    expect(run).toHaveBeenCalledTimes(1)
  })
  it('must not pass: a press already handled is left alone', () => {
    const escapeFirst = vi.fn(() => true)
    const { seen, keys } = setup({ escapeFirst })
    for (const key of ['ArrowDown', 'Escape']) {
      const e = new KeyboardEvent('keydown', { key, cancelable: true })
      e.preventDefault()
      keys.onKeydown(e)
    }
    expect(seen).toEqual([])
    expect(escapeFirst).not.toHaveBeenCalled()
  })
  it('⌘C copies the selection; must not pass: with text selected in the table it is left to the browser', async () => {
    const plain = setup()
    expect(plain.press({ key: 'c', metaKey: true }).defaultPrevented).toBe(true)
    await nextTick()
    expect(plain.copied).toHaveLength(1)
    document.body.innerHTML = ''
    const withText = setup({}, true)
    expect(withText.press({ key: 'c', metaKey: true }).defaultPrevented).toBe(false)
    await nextTick()
    expect(withText.copied).toEqual([])
  })
})

describe('useTableFocus: the restore’s order when the active block leaves (S0224, S0237)', () => {
  function setup(over: Partial<TableProps<Txn, Posting>> = {}) {
    const blocksRef = shallowRef(makeBlocks(5))
    const table = document.createElement('table')
    const button = document.createElement('button')
    table.append(button)
    document.body.append(table)
    const p = props(over)
    const reactiveProps = new Proxy(p, {
      get: (t, k) => (k === 'blocks' ? blocksRef.value : t[k as keyof typeof t]),
    })
    const h = host(() => {
      const blocks = useTableBlocks(reactiveProps)
      const live = useTableSettings(null, 'T', () => COLUMNS, null)
      const model = useColumnModel(
        () => COLUMNS,
        () => live.settings.value,
      )
      const cursor = useTableCursor(reactiveProps, blocks.indexById, model)
      const virtual = {
        instance: { measure: () => undefined },
        virtualizer: ref({ scrollToIndex: () => undefined }),
      } as unknown as TableVirtual<Txn, Posting>
      const focus = useTableFocus({
        props: reactiveProps,
        cursor,
        blocks,
        model,
        cardMode: computed(() => false),
        sort: { sortable: computed(() => []), isSortable: () => false } as never,
        virtual,
        scroller: ref(null),
        tableEl: ref(table),
      })
      return { cursor, focus }
    })
    return { ...h.value, blocksRef, button, errors: h.errors }
  }
  it('the menu closes and a stale edit ends, then the neighbour takes the Tab stop', async () => {
    const { cursor, blocksRef, button } = setup()
    const gone = blocksRef.value[2] as TableBlock<Txn, Posting>
    cursor.activeId.value = gone.id
    cursor.menuFor.value = gone.id
    cursor.menuOpen.value = true
    cursor.editing.value = {
      blockId: gone.id,
      line: 0,
      columnId: 'payee',
      start: '',
      selectAll: true,
      original: gone.block.payee,
      scope: 'block',
      lineCount: gone.lines.length,
    }
    button.focus()
    blocksRef.value = blocksRef.value.filter((b) => b.id !== gone.id)
    await nextTick()
    expect(cursor.menuOpen.value).toBe(false)
    expect(cursor.editing.value).toBeNull()
    expect(cursor.activeId.value).toBe(blocksRef.value[2]?.id)
  })
  it('must not pass: a remapFocus that throws still restores, and its error is not swallowed', async () => {
    const boom = new Error('page')
    const { cursor, blocksRef, errors } = setup({
      remapFocus: () => {
        throw boom
      },
    })
    const gone = blocksRef.value[4] as TableBlock<Txn, Posting>
    cursor.activeId.value = gone.id
    blocksRef.value = blocksRef.value.slice(0, 4)
    await nextTick()
    expect(cursor.activeId.value).toBe(blocksRef.value[3]?.id)
    expect(errors).toEqual([boom])
  })
  it('a remapFocus naming a block the data has wins over the neighbour', async () => {
    const { cursor, blocksRef } = setup({ remapFocus: () => 't4' })
    cursor.activeId.value = 't1'
    blocksRef.value = blocksRef.value.filter((b) => b.id !== 't1')
    await nextTick()
    expect(cursor.activeId.value).toBe('t4')
  })
})

describe('useCardLayout: cards only below the limit (S0249)', () => {
  it('the limit is exclusive: at the limit the table stays a table; one pixel under, cards', async () => {
    const p = props({ cards: { below: 600, lines: [] } })
    const scroller = ref<HTMLElement | null>(null)
    const { cardMode: mode } = host(() =>
      useCardLayout(p, scroller, useTableColumns(p, { apple: true }), () => [], false),
    ).value
    const at = (w: number) => {
      const el = document.createElement('div')
      Object.defineProperty(el, 'offsetWidth', { value: w })
      return el
    }
    scroller.value = at(600)
    await nextTick()
    expect(mode.value).toBe(false)
    scroller.value = at(599)
    await nextTick()
    expect(mode.value).toBe(true)
  })
})

describe('useTablePlace: a new density estimates every block again', () => {
  it('the virtualizer measures again after a density change', async () => {
    const measure = vi.fn()
    const density = ref<'comfortable' | 'compact'>('comfortable')
    const virtual = { instance: { measure }, kept: { place: null }, headHeight: ref(0) } as unknown as TableVirtual<
      Txn,
      Posting
    >
    host(() =>
      useTablePlace(
        computed(() => []),
        () => false,
        ref(null),
        ref(null),
        'p-',
        computed(() => density.value),
        virtual,
      ),
    )
    density.value = 'compact'
    await nextTick()
    await nextTick()
    expect(measure).toHaveBeenCalledTimes(1)
  })
})

describe('DataTable.vue calls its composables in the order their watchers must run (S1049, Brief item 1)', () => {
  // Vue runs the `pre` watchers one change triggers in the order they were made, so the order of these calls is the
  // order of the original's watchers; no behaviour in the suites tells two neighbours apart (verifier round 1: M1,
  // M14), so the order itself is pinned here.
  it('in the original’s order', () => {
    const text = readFileSync(join(process.cwd(), 'src/components/app/table/DataTable.vue'), 'utf8')
    const script = text.slice(0, text.indexOf('</script>'))
    const calls = [...script.matchAll(/= use(\w+)\(/g)].map((m) => m[1])
    expect(calls).toEqual([
      'TablePort',
      'TableColumns',
      'ColumnMenu',
      'ColumnResize',
      'TableBlocks',
      'TableCursor',
      'CardLayout',
      'SortHeaders',
      'TableSelection',
      'TableVirtual',
      'TablePaging',
      'TablePlace',
      'TableFocus',
      'RowMenu',
      'KeyState',
      'CellEdit',
      'TableKeys',
      'TablePointer',
      'NewRows',
    ])
  })
})
