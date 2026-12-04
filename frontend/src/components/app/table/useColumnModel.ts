// The DataTable's column model (A-transactions.md Part B, B.1.4 "useDataTable"), on TanStack Table v9 (ADR-0035):
// which columns show, in which order, how wide, and where a pinned column sticks. TanStack holds the column state
// only; its `data` stays empty and the blocks are drawn directly (B.1.15's fallback, taken from the start: selection is
// the table's own module, sorting is the server's, so nothing needs a TanStack row, and nothing in its store scales
// with the block count). Order, visibility and widths are controlled by the table's settings (S0225,
// `tableSettings.ts`): the menu and the grip change the settings, never TanStack's state directly.
import {
  columnOrderingFeature,
  columnPinningFeature,
  columnSizingFeature,
  columnVisibilityFeature,
  tableFeatures,
  useTable,
} from '@tanstack/vue-table'
import { computed, type ComputedRef } from 'vue'

import { widthOf, type TableSettings } from './tableSettings'
import type { TableColumn } from './types'

const features = tableFeatures({
  columnVisibilityFeature,
  columnOrderingFeature,
  columnSizingFeature,
  columnPinningFeature,
})

/** What a block's cells read of a column: no width (the `<colgroup>` holds it), so a resize redraws no block (P3). */
export interface CellLayout<B, L> {
  readonly column: TableColumn<B, L>
  /** A pinned column's sticky offset from the left edge in CSS px; null when it scrolls. */
  readonly left: number | null
}

interface ColumnLayout<B, L> extends CellLayout<B, L> {
  /** The column's width in CSS px. */
  readonly width: number
}

export interface ColumnModel<B, L> {
  /** The visible columns, pinned first, in order. */
  readonly layout: ComputedRef<readonly ColumnLayout<B, L>[]>
  /** The same columns for the blocks' cells: the same array while no column, order or sticky offset changes. */
  readonly cells: ComputedRef<readonly CellLayout<B, L>[]>
  /** The table's whole width in CSS px. */
  readonly width: ComputedRef<number>
}

/** `columns`: every column the table draws (its own checkbox column first); `settings`: the order, the hidden columns
 * and the widths (a column the settings do not name keeps its place after them, shown, at its initial width). */
export function useColumnModel<B, L>(
  columns: () => readonly TableColumn<B, L>[],
  settings: () => TableSettings,
): ColumnModel<B, L> {
  const byId = computed(() => new Map(columns().map((c) => [c.id, c])))
  const state = computed(() => {
    const s = settings()
    const named = new Set(s.order)
    const hidden = new Set(s.hidden)
    const all = columns()
    return {
      columnOrder: [...all.filter((c) => !named.has(c.id)).map((c) => c.id), ...s.order],
      columnVisibility: Object.fromEntries(all.map((c) => [c.id, !hidden.has(c.id)])),
      columnSizing: Object.fromEntries(all.map((c) => [c.id, widthOf(s, c)])),
      columnPinning: { start: all.filter((c) => c.pinned === true).map((c) => c.id), end: [] },
    }
  })
  const table = useTable({
    features,
    data: [] as never[],
    columns: computed(() =>
      columns().map((c) => ({ id: c.id, header: c.header, size: c.width.initial, minSize: c.width.min })),
    ),
    state,
  })
  // The same array while nothing in it changed: each block takes the cells' layout as a prop, so a new but equal array
  // would redraw every block (P3). TanStack's getters answer a new array on each read.
  const layout = computed((previous: readonly ColumnLayout<B, L>[] | undefined) => {
    const next = read()
    const same =
      previous?.length === next.length &&
      next.every((c, i) => {
        const p = previous[i]
        return p !== undefined && p.column === c.column && p.width === c.width && p.left === c.left
      })
    return same ? previous : next
  })
  const cells = computed((previous: readonly CellLayout<B, L>[] | undefined) => {
    const next = layout.value
    const same =
      previous?.length === next.length &&
      next.every((c, i) => {
        const p = previous[i]
        return p !== undefined && p.column === c.column && p.left === c.left
      })
    return same ? previous : next.map(({ column, left }) => ({ column, left }))
  })
  function read(): ColumnLayout<B, L>[] {
    const out: ColumnLayout<B, L>[] = []
    const start = table.getStartVisibleLeafColumns()
    const centre = table.getCenterVisibleLeafColumns()
    for (const col of [...start, ...centre]) {
      const column = byId.value.get(col.id)
      if (column === undefined) continue
      out.push({ column, width: col.getSize(), left: col.getIsPinned() === 'start' ? col.getStart('start') : null })
    }
    return out
  }
  const width = computed(() => layout.value.reduce((sum, c) => sum + c.width, 0))
  return { layout, cells, width }
}
