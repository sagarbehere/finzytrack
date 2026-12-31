// The DataTable's props and their defaults (S1049, BL-1046): the component's whole input, read by its composables as
// `TableProps`. Kept here, not in the component, so the component's script is its wiring only (INV-12).
import type { KeyAction } from '../keyGroups'
import type { Noun } from './copy'
import type {
  CellEdit,
  PageKey,
  RowMenuItem,
  TableBlock,
  TableCards,
  TableColumn,
  TableGroup,
  TablePaging,
  TableSort,
  TableState,
  TableTree,
} from './types'

export interface DataTableProps<B, L> {
  /** The table's accessible name ("Transactions"). */
  label: string
  columns: readonly TableColumn<B, L>[]
  blocks: readonly TableBlock<B, L>[]
  /** How many blocks the read matches ("Showing X of Y"); null when unknown. */
  total?: number | null
  /** "Showing X of Y <noun>" counts only the blocks `counts` takes, against `total` (null: unknown), when the blocks
   * are of two kinds (S0310: the Activity list counts its changes, never its outside rows); without it every block
   * is counted against the table's `total`. */
  counted?: { counts: (block: B) => boolean; total: number | null; noun: Noun } | null
  /** What a block is, for the copy toast: { one: 'transaction', other: 'transactions' }. */
  noun: Noun
  /** A block's own noun for the copy toast, when the blocks are of two kinds (S0255: the Activity list's changes and
   * outside changes); without it every block is a `noun`. */
  nounOf?: ((block: B) => Noun) | null
  /** The read the blocks come from (the op input: filters and sort); a selection is bound to it (T2). Required on
   * every table (S0233, the S0223 verifier's Q2): a page with no filters passes its operation's name. */
  readKey: string
  /** Blocks can be selected (a checkbox column, Space, Shift+↑/↓, Esc). */
  selectable?: boolean
  /** Grid lines: `rows` (horizontal hairlines) or `ledger` (the transaction grid's variant B, visual-language §7). */
  gridLines?: 'rows' | 'ledger'
  /** Enter opens the active row. */
  onOpen?: ((block: B) => void) | null
  /** What Enter does, in the `?` list ("Show Transactions"; S0329 fix round 1, board 11); "Open the row" without it. */
  openWords?: string
  /** ⌘F moves focus to the page's filter bar. */
  focusFilter?: (() => void) | null
  /** S1066 (R2-T8): ⌘S or ⌘↵ in an open cell, after its edit is kept (`onCommit`): the page saves. */
  onSave?: (() => void) | null
  /** The page's save keys an open cell takes (keep the edit, then `onSave`; S1066). */
  saveActions?: readonly KeyAction[]
  /** The read's state (`useQueryState`): skeleton rows, the empty message, the bar. Without it: the data. */
  state?: TableState | null
  /** The row's ⋯ menu items; without it no ⋯ is drawn and Shift+F10 and a right-click are left alone. */
  rowMenu?: ((block: B) => readonly RowMenuItem[]) | null
  /** A row's name for its ⋯ and menu ("Market Hall, 2026-11-29"); "this row" without it. */
  rowLabel?: ((block: B) => string) | null
  /** The row's accessible name (row mode, not cards; S0329 fix round 1): what a screen reader says of the row, for a
   * fact a cell draws as a control out of the Tab order (Accounts' "incl." words). Without it the row is named by its
   * cells. */
  rowName?: ((block: B) => string) | null
  /** S1046: Esc asks the page first (⌥U's search on the Transactions page: "Esc stops"); true means the page took it
   * (the table neither clears the selection nor passes it on). */
  escapeFirst?: (() => boolean) | null
  /** The page's keys (B.1.5): run with the active block and the selection; listed under `keysTitle`. */
  keys?: readonly PageKey<B>[]
  /** The `?` group's heading for the table's and the page's keys: "This table" by default; a page's own name where
   * its board lists them under it (S0337 fix round 1, BL-0633: board 11's "Accounts"). */
  keysTitle?: string
  /** The words while the first read loads, shown above the skeleton rows (S0337 fix round 1, BL-0633: Accounts'
   * "Reading your accounts…", MR3-30); without them "Loading <noun>…" is said to screen readers only. */
  loadingWords?: string | null
  /** Room for the ⋯ at the row's end (S0337 fix round 1, V4): a column of its own, so the button never covers the
   * last column's words (Accounts' end-aligned balances); without it the ⋯ sits over the row's right edge
   * (Transactions, B.1.4 "Row actions": no column added). */
  menuRoom?: boolean
  /** A save that rewrote ids (S0224): the active block's new id, or null for the neighbour rule. */
  remapFocus?: ((oldId: string) => string | null) | null
  /** The table's name for its stored column settings, unique in the app ("transactions"); with it the table shows
   * the Columns button and keeps its settings per workspace (S0225). Read once, at mount. */
  tableId?: string | null
  /** The column menu offers Comfortable or Compact (the transaction grid only; visual-language §10, Q8). */
  densityToggle?: boolean
  /** `row` (read-only tables) or `cell` (the transaction grid: cell keys and editing; S0237). Read at mount. */
  mode?: 'row' | 'cell'
  /** The read's sort, as the server applied it (S0237); null when the page shows none. */
  sort?: TableSort | null
  /** A header asks for this sort (S0237); without it no header sorts. The page reads again with it. */
  onSort?: ((sort: TableSort) => void) | null
  /** A kept, changed edit of a cell (cell mode; S0237). */
  onCommit?: ((edit: CellEdit) => void) | null
  /** S1067 (BL-1165): why a cell takes no edit now (its row is being saved, it is deleted in the draft, a plugin's
   * line), or null: an edit started there (a typed key, Enter, F2, ⌫, a double click) is refused with these words. */
  readOnly?: ((block: B, line: L | undefined, columnId: string) => string | null) | null
  /** A paged read's two ends (S0226): the table asks for more as the view nears an end, and shows each end's state. */
  paging?: TablePaging | null
  /** The group of each block (S0249): a header row heads each run of a group's loaded blocks. */
  groupOf?: ((block: B) => TableGroup | null) | null
  /** The card layout under a width (S0249; row mode only). Read when it changes. */
  cards?: TableCards | null
  /** Tree rows (S0312): the page's tree from `useTreeRows`, whose `blocks` are this table's blocks. */
  tree?: TableTree | null
}

/** The props as the component reads them: every optional one has its default. */
export type TableProps<B, L> = Readonly<Required<DataTableProps<B, L>>>

/** The defaults of the optional props (`withDefaults`). */
export const TABLE_DEFAULTS = {
  total: null,
  counted: null,
  nounOf: null,
  selectable: false,
  gridLines: 'rows',
  onOpen: null,
  openWords: 'Open the row',
  focusFilter: null,
  onSave: null,
  saveActions: () => [],
  state: null,
  rowMenu: null,
  rowLabel: null,
  rowName: null,
  keys: () => [],
  escapeFirst: null,
  keysTitle: 'This table',
  loadingWords: null,
  menuRoom: false,
  remapFocus: null,
  tableId: null,
  densityToggle: false,
  mode: 'row',
  sort: null,
  onSort: null,
  onCommit: null,
  readOnly: null,
  paging: null,
  groupOf: null,
  cards: null,
  tree: null,
} as const
