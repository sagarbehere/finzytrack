// The column menu's acts (S0225, board 2; A-transactions.md B.1.4 "Per-table settings"): its rows, and show or hide,
// ⌥↑/⌥↓ reorder, the width stepper (← → on a column, − and + by pointer; S1046, R2-D33) and the density. Each act
// changes the table's settings through `useTableSettings` (`live`) and says what it did in a polite status line
// ("Payee, 150 pixels"; "Payee moved to place 3 of 7."); a refused act is said, never silent (INV-33; the
// orchestrator's ruling on the S0225 verifier's Q2). Split from `DataTable.vue` by S1049 (BL-1046), unchanged.
import { computed, nextTick, ref, type ComputedRef, type Ref } from 'vue'

import type { ColumnEntry } from './ColumnMenu.vue'
import { SELECT_COLUMN } from './probe'
import { moveColumn, resizeColumn, setDensity, toggleColumn, WIDTH_STEP, widthOf, type Density } from './tableSettings'
import type { TableColumn } from './types'
import type { LiveTableSettings } from './useTableSettings'

/** A column the grip and the stepper may resize: never the checkbox column, nor one the page fixed. */
export const resizable = <B, L>(c: TableColumn<B, L>): boolean => c.id !== SELECT_COLUMN && c.resizable !== false

export interface ColumnMenuActs {
  /** The column menu's rows: every page column in the table's order. */
  readonly entries: ComputedRef<ColumnEntry[]>
  /** What the last act did, read out politely. */
  readonly status: Readonly<Ref<string>>
  readonly toggle: (id: string) => void
  readonly move: (id: string, delta: -1 | 1) => void
  readonly resize: (id: string, delta: -1 | 1) => void
  readonly density: (d: Density) => void
}

export function useColumnMenu<B, L>(
  columns: () => readonly TableColumn<B, L>[],
  live: LiveTableSettings,
): ColumnMenuActs {
  const entries = computed((): ColumnEntry[] => {
    const s = live.settings.value
    const hidden = new Set(s.hidden)
    const byId = new Map(columns().map((c) => [c.id, c]))
    return s.order.flatMap((id) => {
      const c = byId.get(id)
      if (c === undefined) return []
      // S1046 (R2-D33): the stepper's width, none for a column that cannot be resized
      const width = resizable(c) ? widthOf(s, c) : null
      return [{ id, header: c.header, hideable: c.hideable !== false, shown: !hidden.has(id), width }]
    })
  })
  const status = ref('')
  function say(text: string): void {
    // the same words twice are read twice: the line is emptied first
    status.value = ''
    void nextTick(() => (status.value = text))
  }
  const headerOf = (id: string) => columns().find((c) => c.id === id)?.header ?? id
  function toggle(id: string): void {
    live.apply(toggleColumn(live.settings.value, columns(), id))
  }
  function move(id: string, delta: -1 | 1): void {
    const next = moveColumn(live.settings.value, columns(), id, delta)
    if (next === null) {
      // refused: said, never silent (INV-33; the orchestrator's ruling on the S0225 verifier's Q2)
      const pinned = columns().find((c) => c.id === id)?.pinned === true
      say(pinned ? `${headerOf(id)} cannot be moved.` : `${headerOf(id)} is already ${delta < 0 ? 'first' : 'last'}.`)
      return
    }
    live.apply(next)
    say(`${headerOf(id)} moved to place ${String(next.order.indexOf(id) + 1)} of ${String(next.order.length)}.`)
  }
  function resize(id: string, delta: -1 | 1): void {
    const column = columns().find((c) => c.id === id)
    if (column === undefined) return
    if (column.resizable === false) {
      say(`${column.header} cannot be resized.`)
      return
    }
    const next = resizeColumn(
      live.settings.value,
      columns(),
      id,
      widthOf(live.settings.value, column) + delta * WIDTH_STEP,
    )
    live.apply(next)
    const px = String(widthOf(live.settings.value, column))
    // S1046 (R2-D33): a step past an end is said, never silent
    if (next === null) say(`${column.header} is at its ${delta < 0 ? 'narrowest' : 'widest'}, ${px} pixels.`)
    else say(`${column.header}, ${px} pixels`)
  }
  function density(d: Density): void {
    live.apply(setDensity(live.settings.value, d))
  }
  return { entries, status, toggle, move, resize, density }
}
