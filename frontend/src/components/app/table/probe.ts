// Two names the DataTable's parts share. `SELECT_COLUMN` is the id of the table's own checkbox column (pinned, first,
// drawn when the table is selectable). `RENDER_PROBE` is a test-only hook (A-transactions.md Part B, B.1.13, P3): a
// test provides a function, and each block calls it with its id when it renders, so a test counts which blocks a key
// press redrew. Nothing provides it outside tests.
import type { InjectionKey } from 'vue'

export const SELECT_COLUMN = 'ft-select'

export const RENDER_PROBE: InjectionKey<(id: string) => void> = Symbol('ft-table-render-probe')
