// The DataTable's inputs (A-transactions.md Part B, B.1.4 "Files" and "Options"). A table draws blocks: a block is one
// thing the user selects and opens (a transaction), drawn as one or more lines (its postings); a read-only table's
// block has one line. Block columns draw once per block, spanning its lines; line columns draw on every line.
//
// The input contract (overflow O3): a page never changes a block in place; a changed row is a new block object (Vue
// Query's structural sharing keeps an unchanged entry's object across a refetch). Development and test builds freeze
// every block given to the table, so a mutation throws instead of leaving a stale row on screen.
import type { Component } from 'vue'

export interface TableBlock<B, L> {
  /** Stable for the same entry across reads: the active row and the selection follow it. */
  readonly id: string
  readonly block: B
  readonly lines: readonly L[]
}

/** The props a column's cell component receives. `line` is undefined in a block column. */
export interface CellProps<B, L> {
  block: B
  line: L | undefined
}

export interface TableColumn<B, L> {
  readonly id: string
  /** The header's text, also the column's name for screen readers and the TSV header. */
  readonly header: string
  readonly scope: 'block' | 'line'
  /** What the cell's plain text is, for ⌘C: `number` (an amount, a count: written as the plain decimal, a leading
   * `-` kept) or `text` (ledger text: a payee, an account; a spreadsheet must never read it as a formula). */
  readonly kind: 'text' | 'number'
  /** Widths in CSS px: the starting width and the narrowest it may be (resize: S0225). */
  readonly width: { readonly initial: number; readonly min: number }
  readonly align?: 'start' | 'end'
  /** Stays at the left edge when the table scrolls sideways (`position: sticky`). Pinned columns come first. */
  readonly pinned?: boolean
  /** Draws the cell: gets `CellProps`. */
  readonly cell: Component
  /** The cell's plain text for ⌘C (amounts as plain decimals, `-`, no grouping). */
  copyText(block: B, line: L | undefined): string
}
