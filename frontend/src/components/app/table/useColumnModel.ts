// The DataTable's column model (A-transactions.md Part B, B.1.4 "useDataTable"), on TanStack Table v9 (ADR-0035):
// which columns show, in which order, how wide, and where a pinned column sticks. TanStack holds the column state
// only; its `data` stays empty and the blocks are drawn directly (B.1.15's fallback, taken from the start: selection is
// the table's own module, sorting is the server's, so nothing needs a TanStack row, and nothing in its store scales
// with the block count). Visibility, order and widths from the column menu and per-table settings arrive with S0225 on
// this same model.
import {
  columnPinningFeature,
  columnSizingFeature,
  columnVisibilityFeature,
  tableFeatures,
  useTable,
} from '@tanstack/vue-table'
import { computed, type ComputedRef } from 'vue'

import type { TableColumn } from './types'

const features = tableFeatures({ columnVisibilityFeature, columnSizingFeature, columnPinningFeature })

export interface ColumnLayout<B, L> {
  readonly column: TableColumn<B, L>
  /** The column's width in CSS px. */
  readonly width: number
  /** A pinned column's sticky offset from the left edge in CSS px; null when it scrolls. */
  readonly left: number | null
}

export interface ColumnModel<B, L> {
  /** The visible columns, pinned first, in order. */
  readonly layout: ComputedRef<readonly ColumnLayout<B, L>[]>
  /** The table's whole width in CSS px. */
  readonly width: ComputedRef<number>
}

export function useColumnModel<B, L>(columns: () => readonly TableColumn<B, L>[]): ColumnModel<B, L> {
  const byId = computed(() => new Map(columns().map((c) => [c.id, c])))
  const table = useTable({
    features,
    data: [] as never[],
    columns: computed(() =>
      columns().map((c) => ({ id: c.id, header: c.header, size: c.width.initial, minSize: c.width.min })),
    ),
    initialState: {
      columnPinning: {
        start: columns()
          .filter((c) => c.pinned === true)
          .map((c) => c.id),
        end: [],
      },
    },
  })
  // The same array while nothing in it changed: each block takes the layout as a prop, so a new but equal array would
  // redraw every block (P3). TanStack's getters answer a new array on each read.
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
  return { layout, width }
}
