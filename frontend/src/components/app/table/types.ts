// The DataTable's inputs (A-transactions.md Part B, B.1.4 "Files" and "Options"). A table draws blocks: a block is one
// thing the user selects and opens (a transaction), drawn as one or more lines (its postings); a read-only table's
// block has one line. Block columns draw once per block, spanning its lines; line columns draw on every line.
//
// The input contract (overflow O3): a page never changes a block in place; a changed row is a new block object (Vue
// Query's structural sharing keeps an unchanged entry's object across a refetch). Development and test builds freeze
// every block given to the table, so a mutation throws instead of leaving a stale row on screen.
import type { Component, Ref } from 'vue'

import type { CivilDate } from '../../../domain/brands'
import type { PostingChange, PostingRead } from '../editors/postingForm'
import type { KeyChord } from '../keyGroups'
import type { QueryKind } from '../useQueryState'
import type { Selection } from './selection'
import type { TreeRowFacts } from './tree'

export interface TableBlock<B, L> {
  /** Stable for the same entry across reads: the active row and the selection follow it. */
  readonly id: string
  readonly block: B
  readonly lines: readonly L[]
}

/** The group a block is in (S0249; S-U2 B.4, Part A "ChangeView" item 5: "Added · 3", "Changed · 410"): the table draws a
 * header row before each run of a group's loaded blocks, only for groups with a loaded block. `count` is the page's
 * (the whole read's, so a paged group says "Changed · 410" with 100 loaded); null when not known. A group's blocks must
 * be together in the data: one `id` in two runs is refused (`groups.ts`). */
export interface TableGroup {
  readonly id: string
  readonly label: string
  readonly count: number | null
}

/** One line of a card (S0249): the page's column ids drawn on it, in order. `meta`: the small first line of board 3
 * ("2026-12-02 14:32 · Claude Desktop"), its items separated by "·". */
interface CardLine {
  readonly columns: readonly string[]
  readonly meta?: boolean
}

/** The card layout of a row-mode table (S0249; S-U2 D7, EP-31, board 3): while the table's own region is narrower than
 * `below` CSS px, each block is drawn as a card of these lines, with its checkbox and ⋯ always shown. */
export interface TableCards {
  readonly below: number
  readonly lines: readonly CardLine[]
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
  /** Widths in CSS px: the starting width and the narrowest it may be (a drag or ⌥← never goes below it; S0225). */
  readonly width: { readonly initial: number; readonly min: number }
  readonly align?: 'start' | 'end'
  /** Stays at the left edge when the table scrolls sideways (`position: sticky`). Pinned columns come first and keep
   * their place (the column menu reorders only the others). */
  readonly pinned?: boolean
  /** False: always shown, marked "always" in the column menu (S0225). Default true. */
  readonly hideable?: boolean
  /** Hidden until the user shows it in the column menu (v0.3's Flag, Memo; S0225). Default false. */
  readonly hidden?: boolean
  /** False: no grip on its header and no width keys (S0225). Default true. */
  readonly resizable?: boolean
  /** The server's sort key for this column (`date`, `amount`, `payee`; shared-layer §5 SQ5): its header sorts the table
   * when the table has `onSort` (S0237). The table never sorts its blocks itself. */
  readonly sortKey?: string
  /** The direction a first press on the header sorts in (S1045 V6: Amount starts largest first). Default ascending. */
  readonly firstSort?: 'asc' | 'desc'
  /** The id of the page's line that says how this column sorts (S1045, R2-D20): while the table is sorted by it, the
   * header is described by that line (`aria-describedby`), so the words are on screen, never hover-only (R2-D26). */
  readonly sortHelpId?: string
  /** Cell mode only (S0237): the cell can be edited. `text` is the plain text editor over the value it gives; S1055
   * (TS15) adds the flag, the tags and links as chips, and the account and commodity pickers (`CellEditor`). */
  readonly editor?: CellEditor<B, L>
  /** Draws the cell: gets `CellProps`. */
  readonly cell: Component
  /** S1046 (R2-D26): the cell also gets `focused: boolean`, whether its row has focus, so it can show on
   * focus what a pointer sees on hover (the Status cell's words). Default false. */
  readonly focusAware?: boolean
  /** The cell's plain text for ⌘C (amounts as plain decimals, `-`, no grouping). */
  copyText(block: B, line: L | undefined): string
}

/** A cell's editor (S0237; S1055, A-transactions B.2.3 "Editors in cells"): each edits the text `value` gives and gives
 * text back through `onCommit`, never parsed here. `text`: the plain text editor; `flag`: one character of Beancount's
 * flags; `chips`: tags and links as the ledger writes them (`#trip ^inv-12`); `account`: a declared account open on
 * `openOn` (INV-15); `commodity`: a commodity the ledger has (`commodities.list`). S1058 (TS16): `posting`, the posting
 * editor of an amount cell (units, commodity, cost and price), which also gives the change (`CellEdit.posting`). */
export type CellEditor<B, L> =
  | EditorOf<'text' | 'flag' | 'chips', B, L>
  | (EditorOf<'account', B, L> & {
      /** The workspace whose accounts are offered. */
      readonly ws: string
      /** The posting's date: only the accounts open then (Beancount's rule, `choices.ts`). */
      openOn(block: B, line: L | undefined): CivilDate | undefined
    })
  | (EditorOf<'commodity', B, L> & {
      /** The workspace whose commodities are offered. */
      readonly ws: string
    })
  | (EditorOf<'posting', B, L> & {
      /** The workspace whose commodities are offered. */
      readonly ws: string
      /** What the block's booked rows (`lines`) state about the written posting of row `line` (`postingForm.readPosting`).
       * `value` is the posting's amount part as it reads, so a refetch that changed it ends the edit. */
      posting(block: B, lines: readonly L[], line: number): PostingRead
      /** S1074 (BL-1178): the server's check of a kept change: its refusal, or null to keep. None: kept at once. */
      readonly check?: (block: B, lines: readonly L[], line: number, change: PostingChange) => Promise<string | null>
    })

interface EditorOf<K extends string, B, L> {
  readonly kind: K
  value(block: B, line: L | undefined): string
}

/** A kept edit (S0237; B.1.4 `onCommit`): the cell's block, its line (null in a block column) and column, and the text
 * the user left in the editor. Sent only when the text changed. */
export interface CellEdit {
  readonly blockId: string
  readonly line: number | null
  readonly columnId: string
  readonly value: string
  /** S1058: the posting editor's change, the propose step's shape (only the parts the user changed). */
  readonly posting?: PostingChange
}

/** The table's sort (S0237; the server's: shared-layer §5 SQ5). */
export type { SortState as TableSort } from './gridKeys'

/** A key the page declares (A-transactions.md B.1.5 "The page's keys"): run from the table with the active block and
 * the selection, never while typing; listed in the `?` group "This table". One equal to a table key or a shell chord is
 * refused (O4). */
export interface PageKey<B> {
  readonly key: KeyChord
  readonly label: string
  run(context: { readonly block: B | null; readonly selection: Selection }): void
}

/** What the table reads of its read's state (`useQueryState`'s view; QueryState's table mode, S0233). */
export interface TableState {
  readonly kind: Readonly<Ref<QueryKind>>
  /** The first read is past the display delay ("Still working…"). */
  readonly slow: Readonly<Ref<boolean>>
  /** The rows on screen are being read again (the bar). */
  readonly updating: Readonly<Ref<boolean>>
}

/** One end of the loaded pages (S0226): nothing under way, a page being read, or the last read of it failed. */
type PagingEnd = 'idle' | 'loading' | 'failed'

/** A paged read's two ends (S0226; `api/pages.ts`' `useCursorPages` gives it): the table asks for the next or the
 * previous page when the drawn rows near that end, and draws that end's state. */
export interface TablePaging {
  readonly hasNext: boolean
  readonly hasPrevious: boolean
  /** The read is under way (a first read, a re-read or an end): no end is asked for meanwhile. */
  readonly busy: boolean
  readonly next: PagingEnd
  readonly previous: PagingEnd
  /** Asks for the next page; true when its read started (false: busy, or the shown pages' re-read failed, S1046). */
  loadNext(): boolean
  loadPrevious(): void
}

/** A tree's state, as the table reads and changes it (S0312; A-accounts.md B.7 "Shared"): a page makes it with
 * `useTreeRows`, which also gives the table its blocks (the shown rows). */
export interface TableTree {
  /** Row `id`'s treegrid facts, shown or not; undefined for an id not in the tree. Reactive. */
  facts(id: string): TreeRowFacts | undefined
  /** A page's misuse of its tree (an id seen twice), refused by the table. Reactive. */
  problems(): readonly string[]
  setExpanded(id: string, open: boolean): void
  toggle(id: string): void
  expandAll(): void
  collapseAll(): void
  /** S0313: opens every row with the parent of row `id` (`*`). */
  expandSiblings(id: string): void
  /** S0313: the shown row `id`'s name for type-ahead (Accounts: the last segment). Reactive. */
  name(id: string): string
}

/** One item of the DataTable's ⋯ menu (`RowMenu.vue`, S0233). */
export interface RowMenuItem {
  readonly label: string
  /** The item's key, shown beside it (the page runs it as one of its keys too). */
  readonly keys?: KeyChord
  readonly disabled?: boolean
  /** A line under the label (S0280: why a disabled Undo is not offered), seen and heard with the item. */
  readonly note?: string
  run(): void
}
