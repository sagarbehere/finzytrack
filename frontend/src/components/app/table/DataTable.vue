<script setup lang="ts" generic="B, L">
// The one table component (D7; shared-layer §6 "DataTable"; A-transactions.md Part B, B.1.4-B.1.5; L9-15). Row mode
// (S0223): read-only tables, and later the transaction grid's shared half. Markup only (INV-12): the key map, the
// selection and the copy are pure modules (`gridKeys`, `selection`, `copy`), the column model is `useColumnModel`.
//
// - **Blocks** (inventory 1.1-1.2): each block is its own `<tbody>`; a block column spans the block's lines.
// - **Virtualized by block, always** (1.17-1.19, D5; one path, EP-30): only the blocks near the view are drawn, with a
//   spacer `<tbody>` (presentation, hidden from screen readers, O5) before, between and after them; heights are
//   estimated per line, then measured; 6 blocks of overscan; **the active block is always drawn**, so scrolling never
//   unmounts focus (1.19, P4).
// - **Sticky** header and pinned left columns (1.8-1.9), on the card's background, in both themes.
// - **One Tab stop, roving** (INV-33; B.1.5): the active block's first cell has `tabindex="0"` and real focus. The
//   active position is a block id, never an index: new data with the same id keeps it (a refetch, a sort, a new page).
// - **Focus restore** (S0224; B.1.5, B.1.16 Q2): when the active id leaves the data, the position goes to the page's
//   `remapFocus(oldId)` if the data has it, else to the block now at the old index, else the last (`focusRestore.ts`);
//   focus follows only when it was in the table or its ⋯ menu, never scrolling (the new active block is the pinned
//   one, so it is drawn where it is). Found from the data before the DOM changes, never from `focusout` (WebKit sends
//   none for a removed element, S0198 F1). With no block left, focus goes to the table's region. `activeCell()` is a
//   dialog's return target: a dialog opened from a row whose block left meanwhile returns focus to the neighbour.
//   The focused row is marked across the whole row (owner, 2026-12-04: "Mark the whole row"; `DataTableBlock`).
// - The table marks each key it uses handled (`preventDefault`), so the shell's window listener skips it and every
//   other key (⌘1-⌘8, ⌘K, ⌘R, `?`, ⌥T) still reaches the shell; Esc is marked only when it cleared a selection.
// - **Selection** by block, bound to the read it was made in (`readKey`; technical review T2): a new read key clears it
//   and a polite status line says "Selection cleared: the filter changed."
// - **⌘C** copies the selected blocks, else the active block, as TSV through the app's port; the toast says exactly
//   what was written (T3); a refused copy says "The system did not allow copying." and claims nothing.
//   Text the user selected in the table is left for the browser to copy; text a spreadsheet would run as a formula is
//   written as text (`copy.ts`).
// - "Showing X of Y" (Y the read's total when known).
// - **S0233:** the read's states inside the table (QueryState's table mode: skeleton rows under the kept header, the
//   empty message, "Still working…", the bar while it reads again); the ⋯ menu (`RowMenu`: `.`, Shift+F10, a
//   right-click or the ⋯ drawn over the active, focused or hovered row's right edge; focus back on the row's cell when
//   it closes); the header checkbox and ⌘A (select or clear the loaded blocks; v0.3's 5.2); the page's keys, refused
//   when one equals a table key or a shell chord (O4), and the `?` group "This table" while the table is mounted.
// - **S0225, the columns:** with a `tableId`, a "Columns" button beside "Showing" opens the column menu (`ColumnMenu`:
//   show or hide, ⌥↑/⌥↓ reorder, ⌥←/⌥→ width, the density with `densityToggle`, "Reset this table" with Undo); a grip
//   on each resizable header's right edge resizes by pointer (capture: mouse, pen, touch), live, never below the
//   column's minimum, stored when the drag ends; the settings are kept per table and per workspace through the app's
//   port (`useTableSettings`, `tableSettings.ts`). A drag redraws no block (the blocks take a layout without widths).
// - **S0237, sort headers:** a column with a `sortKey` in a table with `onSort` sorts from its header: ↑ on the first row
//   reaches the header row (the active column's header if it sorts, else the sorted one's, else the first sortable), ← →
//   Home End move among the sortable headers, Enter or a press asks the page for the next sort (`nextSort`: a new key
//   ascending, the same key reversed), ↓ returns to the first row. The server sorts (shared-layer §5 SQ5); the table
//   never reorders its blocks. The sorted header shows ↑ or ↓ and carries `aria-sort`; a focused header takes the
//   active cell's ring. A press on a grip never sorts.
// - **S0237, cell mode** (`mode: 'cell'`): the active position is a cell (block id, line, column id); ← → move between
//   visible columns, ↑ ↓ by line or by block (`gridKeys`), the focused cell is ringed (row mode keeps the whole-row
//   mark). Enter, F2, any typed character (the page's letter shortcuts are ⌥+letter, owner 2026-12-04) or a double click edits an editable cell with the plain
//   text editor (`CellEditor`); Enter keeps and moves down, Tab and Shift+Tab keep and move, Esc cancels with focus back
//   on the cell, a press elsewhere keeps. A kept, changed edit goes to the page through `onCommit`; a cancelled or
//   unchanged one, or one whose block left the data or came back with other lines or another value there, sends
//   nothing. The edited block is always drawn (it is the active
//   one, and pinned again by name), and an edit redraws only its block (P3).
// - **S0226, paging** (`paging`, from `api/pages.ts`' `useCursorPages`): when the rows in view come within the overscan
//   of the last loaded block, the table asks for the next page (the first: the previous page), once that end is idle
//   and nothing is being read. An end being read shows "Loading more…" at that end, outside the scroll region; a
//   failed end shows "Could not load more." with Try again there, and the rows stay (no toast, no stale strip: that is
//   the read's, B.1.3). **The view keeps its place (S1032, BL-1076; `anchor.ts`)**, by what the page shows, as one
//   mechanism: the virtualizer never moves the view itself (no anchor, no size correction); the table notes the row at
//   the top of the view at every scroll and, after each redraw and each change of the table's height, scrolls by
//   however far that row moved in the region's content (pages leaving or coming back above, rows arriving in front, a
//   block measured or re-estimated above the view, a row that grew in the web font, also when the virtualizer learns
//   the sizes late: CI's Linux WebKit reported them late, S1030). A scroll the table has not heard of yet is a new place
//   and is never undone; the noted row is always drawn. Two exceptions: while a key's scroll command runs, the command
//   owns the view, and when blocks change meanwhile (a page arrives or leaves within it) it follows its block to its new
//   index, so the focused row stays in view rather than the row at the top (fix round 1); and a row above the view that
//   changes size with no redraw moves the view until the browser reports the table's new size, then the place is put
//   back. It replaces S0226's virtualizer anchor, S1023's end rule and S1030's
//   `placeKeeper`. The blocks are handed to the virtualizer for measuring once a redraw is whole (a measurement forced
//   in the middle of one clamped the scroll position: End lost its place), and an end is asked for at the place the
//   region is scrolled to, which the virtualizer may not have heard of yet. The browser's own scroll anchoring is off on
//   the region and on everything in it (`overflow-anchor: none`; S0226: WebKit's moved the view a second time; S1029).
//   **S1027 (BL-1067; owner, 2026-12-19: "C"):** a list at its very top (offset 0, no page left above) shows the rows
//   that arrive in front (the table keeps nothing there), so the newest row is the first one seen; a list scrolled down
//   keeps its place and draws one line "N new <noun> ↑" over the top of its rows (the table's noun: "3 new changes ↑",
//   "1 new transaction ↑"), a button reached by Tab before the rows (never by hover), which goes to the top and
//   focuses the first row (Enter or a press); it leaves at the top, by hand or by it, and at a new read.
// - **S1027 (the UX red team's UX-9):** the header row's background spans the region's whole width (a strip behind it,
//   above the rows), so no text of a row scrolled under it shows beside a table narrower than its region.
// - **S0249, group header rows** (`groupOf`; S-U2 B.4, shared-layer §6 "the group header is a row, not a stop of its
//   own"): a header ("Added · 3", read "Added, 3 transactions") is the first row of each run's first block
//   (`DataTableBlock`), so it is measured with that block and no block index changes: the keys, the selection, the
//   copy, paging, pinning and focus restore see blocks only, and a press or focus on a header does nothing. A group id
//   in two runs is refused like a page key (`groups.ts`).
// - **S0249, the card layout** (`cards`; S-U2 D7, EP-31, board 3): while the region is narrower than `cards.below`
//   (its own width, read at mount and by a ResizeObserver in the next frame), each block is one card in one gridcell,
//   its checkbox and ⋯ always drawn; no header row (so no sort headers), no header checkbox (⌘A stays). The keys, the
//   Tab stop, the selection, paging and virtualization are the table's own. A switch between layouts keeps the active
//   row, and focus on it when focus was in the table; an open ⋯ menu closes (its anchor is redrawn). Row mode only.
// - **S0252:** while no rows are drawn (loading, empty) the table is as wide as its region, so the region never scrolls
//   sideways with nothing in it to focus (axe's scrollable-region-focusable; the Activity page's empty state).
// - **S0257:** `activateBlock(id)` (exposed) makes a loaded block the active one and focuses it, as ↓ would (the
//   Activity page's ⌥J); an id no loaded block has moves nothing.
// - **S1045:** `selectAll()` ("Select all N matching": the whole read, bound to its read key), `clearSelection()` and
//   `copy()` (⌘C's) are exposed for a page's selection bar (the Transactions page). `keepLoaded(ids)` (fix round 1, V1):
//   after the ledger changed and the held pages were read again, the page hands the loaded block ids, and selected
//   blocks no longer among them are let go (`selection.ts` `keepLoaded`), with "Selection updated: the ledger
//   changed." (or "cleared"). A column's `firstSort` is the direction a first press on its header asks for (V6;
//   ascending by default). A column's `sortHelpId` names the page's line that says how it sorts (R2-D20): while the
//   table is sorted by it, the header is described by that line (`aria-describedby`).
// - **S1046 (A-transactions TS12):** `escapeFirst` lets a page take Esc before the table's own (⌥U's search stops and
//   the selection stays); a column with `focusAware` gets `focused` (its row holds focus), so a cell can
//   show on focus what a pointer sees on hover (the Status cell's words, R2-D26); the ⋯ is named with Shift+F10, its
//   key (R2-D1); the column menu's width stepper (← → on a column's item, − and + by pointer; R2-D33) says a step
//   past an end ("Payee is at its narrowest, 80 pixels.").
// - **S0312, tree rows** (`tree`, from `useTreeRows`; A-accounts.md B.7 "Shared", B.10 UI0a, MR9, MR2-9): the blocks
//   are the shown rows of the page's tree and the table is a `treegrid`: each row carries `aria-level`,
//   `aria-posinset`, `aria-setsize` and, on a parent, `aria-expanded`; the first page column is indented one step per
//   level (24 px, 16 px compact) with a chevron on a parent (a press opens or closes it; not a Tab stop and hidden from
//   screen readers, the row's state says it) and a spacer of its width on a leaf. When the active row leaves the shown
//   rows because an ancestor closed, the Tab stop (and focus, when it was in the table) goes to the nearest shown
//   ancestor, after the page's `remapFocus` and before the neighbour rule. No row is pinned. A tree with cell mode,
//   groups, cards or paging is refused as a misused `groupOf` is (no page needs them).
import { useVirtualizer, type Range } from '@tanstack/vue-virtual'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onUpdated,
  ref,
  shallowRef,
  toRaw,
  useId,
  useTemplateRef,
  watch,
} from 'vue'

import { formatCount } from '../../../domain/format'
import { KEYS } from '../keyActions'
import {
  chordText,
  keepAccepted,
  keysText,
  matchesChord,
  pageKeyProblems,
  pressFacts,
  pressIs,
  useKeyGroup,
  useKeyRegistry,
  type KeyAction,
  type KeyChord,
} from '../keyGroups'
import { STILL_WORKING } from '../timing'
import { imeKey, isTypingTarget } from '../typing'
import { showToast } from '../useToasts'
import { cardProblems } from './cards'
import { COPY_REFUSED, copyPlan, tsv, type Noun } from './copy'
import DataTableBlock, { type CardCells } from './DataTableBlock.vue'
import {
  arrivedInFront,
  atVeryTop,
  commandOf,
  commandUnderWay,
  followCommand,
  neverAdjust,
  placeTarget,
  rowAtTop,
  STILL,
  type Command,
  type DrawnRow,
  type Place,
} from './anchor'
import { restoreTarget } from './focusRestore'
import { nextMatch, shownAncestor } from './tree'
import { firstRowIndexes, groupHeads } from './groups'
import {
  gridEffect,
  gridKey,
  nextSort,
  type CellState,
  type EditorExit,
  type RowEffect,
  type RowState,
  type TreeKeyState,
} from './gridKeys'
import ColumnMenu, { type ColumnEntry } from './ColumnMenu.vue'
import { SELECT_COLUMN } from './probe'
import RowMenu, { type RowMenuItem } from './RowMenu.vue'
import {
  clear,
  emptySelection,
  extend,
  headerPress,
  headerState,
  isEmpty,
  isSelected,
  keepLoaded,
  rebind,
  selectAllMatching,
  selectLoaded,
  toggle,
  type Selection,
} from './selection'
import { Button } from '../../ui/button'
import { useClipboard } from '../clipboard'
import { useTablePort } from './tablePort'
import { moveColumn, resizeColumn, setDensity, toggleColumn, WIDTH_STEP, widthOf, type Density } from './tableSettings'
import type {
  CellEdit,
  PageKey,
  TableBlock,
  TableCards,
  TableColumn,
  TableGroup,
  TablePaging,
  TableSort,
  TableState,
  TableTree,
} from './types'
import { useColumnModel } from './useColumnModel'
import { useTableSettings } from './useTableSettings'

const props = withDefaults(
  defineProps<{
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
    /** A paged read's two ends (S0226): the table asks for more as the view nears an end, and shows each end's state. */
    paging?: TablePaging | null
    /** The group of each block (S0249): a header row heads each run of a group's loaded blocks. */
    groupOf?: ((block: B) => TableGroup | null) | null
    /** The card layout under a width (S0249; row mode only). Read when it changes. */
    cards?: TableCards | null
    /** Tree rows (S0312): the page's tree from `useTreeRows`, whose `blocks` are this table's blocks. */
    tree?: TableTree | null
  }>(),
  {
    total: null,
    counted: null,
    nounOf: null,
    selectable: false,
    gridLines: 'rows',
    onOpen: null,
    openWords: 'Open the row',
    focusFilter: null,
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
    paging: null,
    groupOf: null,
    cards: null,
    tree: null,
  },
)
defineSlots<{ toolbar(): unknown; empty(): unknown }>()
const emit = defineEmits<{ selectionChange: [selection: Selection] }>()

/** Estimated height of one line: 14 px text at 1.5 with 11 px padding above and below (comfortable), 13.5 px with
 * 6 px (compact, visual-language §10); the virtualizer measures every drawn block anyway. */
const LINE_PX: Record<Density, number> = { comfortable: 44, compact: 33 }
/** Estimated height of a group header row (12.5 px text at 1.5, 6 px padding above and below, a 1 px line) and of a
 * card line (S0249); measured anyway. */
const HEAD_PX = 33
const CARD_LINE_PX = 24
const CARD_PADDING_PX = 30
const OVERSCAN = 6

const port = useTablePort()
const copyText = useClipboard()
const registry = useKeyRegistry()
const scroller = useTemplateRef<HTMLElement>('scroller')
const head = useTemplateRef<HTMLElement>('head')
const tableEl = useTemplateRef<HTMLElement>('table')

// --- Columns ---------------------------------------------------------------------------------------------------
const SELECT: TableColumn<B, L> = {
  id: SELECT_COLUMN,
  header: 'Selected',
  scope: 'block',
  kind: 'text',
  width: { initial: 44, min: 44 },
  pinned: true,
  cell: { render: () => null },
  copyText: () => '',
}
const allColumns = computed(() => (props.selectable ? [SELECT, ...props.columns] : props.columns))

// --- Column settings (S0225) -----------------------------------------------------------------------------------
const live = useTableSettings(props.tableId, props.label, () => props.columns, port.settings?.() ?? null)
const model = useColumnModel(
  () => allColumns.value,
  () => live.settings.value,
)
const density = computed((): Density => (props.densityToggle ? live.settings.value.density : 'comfortable'))
/** The column menu's rows: every page column in the table's order. */
const columnEntries = computed((): ColumnEntry[] => {
  const s = live.settings.value
  const hidden = new Set(s.hidden)
  const byId = new Map(props.columns.map((c) => [c.id, c]))
  return s.order.flatMap((id) => {
    const c = byId.get(id)
    if (c === undefined) return []
    // S1046 (R2-D33): the stepper's width, none for a column that cannot be resized
    const width = resizable(c) ? widthOf(s, c) : null
    return [{ id, header: c.header, hideable: c.hideable !== false, shown: !hidden.has(id), width }]
  })
})
/** What a column act did, read out politely ("Payee, 150 pixels"; "Payee moved to place 3 of 7."). */
const columnStatus = ref('')
function say(text: string): void {
  // the same words twice are read twice: the line is emptied first
  columnStatus.value = ''
  void nextTick(() => (columnStatus.value = text))
}
const headerOf = (id: string) => props.columns.find((c) => c.id === id)?.header ?? id
function onToggleColumn(id: string): void {
  live.apply(toggleColumn(live.settings.value, props.columns, id))
}
function onMoveColumn(id: string, delta: -1 | 1): void {
  const next = moveColumn(live.settings.value, props.columns, id, delta)
  if (next === null) {
    // refused: said, never silent (INV-33; the orchestrator's ruling on the S0225 verifier's Q2)
    const pinned = props.columns.find((c) => c.id === id)?.pinned === true
    say(pinned ? `${headerOf(id)} cannot be moved.` : `${headerOf(id)} is already ${delta < 0 ? 'first' : 'last'}.`)
    return
  }
  live.apply(next)
  say(`${headerOf(id)} moved to place ${String(next.order.indexOf(id) + 1)} of ${String(next.order.length)}.`)
}
function onResizeColumn(id: string, delta: -1 | 1): void {
  const column = props.columns.find((c) => c.id === id)
  if (column === undefined) return
  if (column.resizable === false) {
    say(`${column.header} cannot be resized.`)
    return
  }
  const next = resizeColumn(
    live.settings.value,
    props.columns,
    id,
    widthOf(live.settings.value, column) + delta * WIDTH_STEP,
  )
  live.apply(next)
  const px = String(widthOf(live.settings.value, column))
  // S1046 (R2-D33): a step past an end is said, never silent
  if (next === null) say(`${column.header} is at its ${delta < 0 ? 'narrowest' : 'widest'}, ${px} pixels.`)
  else say(`${column.header}, ${px} pixels`)
}
function onDensity(d: Density): void {
  live.apply(setDensity(live.settings.value, d))
}
const resizable = (c: TableColumn<B, L>) => c.id !== SELECT_COLUMN && c.resizable !== false

// Resize by pointer (1.11-1.13): the grip follows the pointer with capture (mouse, pen, touch), the width shown live and
// stored once, when the drag ends (or is cancelled, or the table goes, with the width reached).
const dragging = ref<string | null>(null)
let drag: { id: string; pointer: number; x: number; start: number } | null = null
function onGripDown(e: PointerEvent, id: string): void {
  const column = props.columns.find((c) => c.id === id)
  // a second pointer (another finger) while a drag is under way is ignored (S0225 verifier V3)
  if (drag !== null || column === undefined || e.button !== 0 || !(e.currentTarget instanceof HTMLElement)) return
  e.preventDefault() // no text selection, no focus move
  e.currentTarget.setPointerCapture(e.pointerId)
  drag = { id, pointer: e.pointerId, x: e.clientX, start: widthOf(live.settings.value, column) }
  dragging.value = id
}
function onGripMove(e: PointerEvent): void {
  if (drag === null || e.pointerId !== drag.pointer) return
  live.preview(resizeColumn(live.settings.value, props.columns, drag.id, drag.start + e.clientX - drag.x))
}
function onGripEnd(e: PointerEvent): void {
  if (drag === null || e.pointerId !== drag.pointer) return
  endDrag()
}
function endDrag(): void {
  drag = null
  dragging.value = null
  live.commit()
}
onBeforeUnmount(() => {
  if (drag !== null) endDrag()
})
const copyColumns = computed(() => model.layout.value.map((c) => c.column).filter((c) => c.id !== SELECT_COLUMN))
/** The ⋯ column (zero wide, after the others) is drawn when the page gives a row menu. */
const hasMenu = computed(() => props.rowMenu !== null)
/** S1046 (R2-D1): the ⋯'s key, written for this platform (Shift+F10; `.` is no key since S1027). */
const menuKeys = keysText(KEYS.table.menu, port.apple)
/** The ⋯'s own column: 40 px with `menuRoom` (the button, 28 px, and its 6 px inset each side), else none. */
const menuWidth = computed(() => (hasMenu.value && props.menuRoom ? 40 : 0))
/** The grid's columns: one in card mode (the card holds its checkbox and ⋯). */
const colCount = computed(() => (cardMode.value ? 1 : model.layout.value.length + (hasMenu.value ? 1 : 0)))

// --- States (QueryState's table mode, S0233) ---------------------------------------------------------------------
const kind = computed(() => props.state?.kind.value ?? 'data')
const slow = computed(() => props.state?.slow.value ?? false)
const updating = computed(() => props.state?.updating.value ?? false)

// --- Blocks: the input contract (O3) ---------------------------------------------------------------------------
/** Freezes a block's whole tree (its lines and every nested object), so a change made in place anywhere throws. */
function deepFreeze(value: unknown): void {
  if (typeof value !== 'object' || value === null) return
  const raw: object = toRaw(value)
  if (Object.isFrozen(raw)) return
  Object.freeze(raw)
  for (const child of Object.values(raw)) deepFreeze(child)
}
if (import.meta.env.DEV)
  watch(
    () => props.blocks,
    (blocks) => {
      for (const b of blocks) deepFreeze(b)
    },
    { immediate: true },
  )
/** The blocks drawn: none while the read loads or is empty (its skeleton or message is drawn instead). */
const shown = computed(() => (kind.value === 'data' ? props.blocks : []))
const indexById = computed(() => new Map(props.blocks.map((b, i) => [b.id, i])))
const order = computed(() => props.blocks.map((b) => b.id))

// --- Group header rows (S0249) -------------------------------------------------------------------------------
/** The header of each block that starts a run of its group (null for the others), by block index. */
const groups = computed(() => groupHeads(props.blocks, props.groupOf, props.noun))
const heads = computed(() => groups.value.heads)
/** A page's misuse, refused as a page key is: in development and tests it throws; a shipped build says so in the
 * console and draws what it was given. */
function refuse(problems: readonly string[]): void {
  if (problems.length === 0) return
  const text = `DataTable: ${problems.join('; ')}`
  if (import.meta.env.DEV) throw new Error(text)
  console.error(text)
}
watch(
  () => groups.value.problems,
  (problems) => {
    refuse(problems)
  },
  { immediate: true },
)
watch(
  () => props.cards,
  (cards) => {
    refuse(cardProblems(cards, props.columns, props.mode))
  },
  { immediate: true },
)
/** S0312: what a tree may not be combined with (no page needs it), and the page's own tree problems. */
watch(
  () => {
    const tree = props.tree
    if (tree === null) return []
    const out = [...tree.problems()]
    const misuse = (what: string) => out.push(`tree rows cannot be combined with ${what}`)
    if (props.mode === 'cell') misuse('cell mode')
    if (props.groupOf !== null) misuse('groups (groupOf)')
    if (props.cards !== null) misuse('cards')
    if (props.paging !== null) misuse('paging')
    return out
  },
  (problems) => {
    refuse(problems)
  },
  { immediate: true },
)
/** A row's tree facts for its block (S0312); primitives, so a toggle redraws only the rows whose facts changed (P3). */
const treeFacts = (id: string) => props.tree?.facts(id) ?? null
/** The indentation step per level: 24 px, 16 px in the compact density (A-accounts.md MR9). */
const treeStep = computed(() => (density.value === 'compact' ? 16 : 24))

// --- Active block (the one Tab stop) ---------------------------------------------------------------------------
const activeId = ref<string | null>(null)
/** The block whose cell holds real focus: the whole row is marked (owner, 2026-12-04: "Mark the whole row"). */
const focusedId = ref<string | null>(null)
const activeIndex = computed(() => (activeId.value === null ? null : (indexById.value.get(activeId.value) ?? null)))
/** The block that holds the Tab stop: the active one, else the first. */
const tabStopId = computed(() => (activeIndex.value === null ? (props.blocks[0]?.id ?? null) : activeId.value))

// --- Cell mode and the header row (S0237) ----------------------------------------------------------------------
const cellMode = props.mode === 'cell'

// --- The card layout (S0249) ---------------------------------------------------------------------------------
/** The region's width, with its scrollbar (so a scrollbar that comes or goes never flips the layout); 0 until laid
 * out. A new width reaches the table in the next frame, never inside the observer's delivery (BL-0403). */
const regionWidth = ref(0)
let widthObserver: ResizeObserver | null = null
let widthFrame: number | null = null
function cancelWidthFrame(): void {
  if (widthFrame !== null) cancelAnimationFrame(widthFrame)
  widthFrame = null
}
watch(scroller, (el) => {
  widthObserver?.disconnect()
  cancelWidthFrame()
  if (el === null) return
  regionWidth.value = el.offsetWidth
  if (typeof ResizeObserver === 'undefined') return
  widthObserver = new ResizeObserver(() => {
    cancelWidthFrame()
    widthFrame = requestAnimationFrame(() => {
      widthFrame = null
      regionWidth.value = el.offsetWidth
    })
  })
  widthObserver.observe(el)
})
onBeforeUnmount(() => {
  widthObserver?.disconnect()
  cancelWidthFrame()
})
/** Cards are drawn: a row-mode table with a card layout whose region is laid out narrower than its limit. */
const cardMode = computed(() => {
  const cards = props.cards
  return cards !== null && !cellMode && regionWidth.value > 0 && regionWidth.value < cards.below
})
/** The card's lines over the visible columns (a column the column menu hid is left out): the same array while the
 * columns and the layout do not change, so no block redraws for nothing (P3). */
const cardLines = computed((): readonly CardCells<B, L>[] | null => {
  const cards = props.cards
  if (!cardMode.value || cards === null) return null
  const byId = new Map(model.cells.value.map((c) => [c.column.id, c]))
  return cards.lines.map((line) => ({
    meta: line.meta === true,
    cells: line.columns.flatMap((id) => {
      const cell = byId.get(id)
      return cell === undefined ? [] : [cell]
    }),
  }))
})
/** `aria-rowindex` of each block's first line: the header row is 1, then the group headers and loaded lines in order;
 * in card mode one row per card, from 1 (BL-0427). */
const rowIndexes = computed(() => firstRowIndexes(props.blocks, heads.value, cardMode.value))
/** Cell mode's active line and column (with the active block, the active cell). */
const activeLine = ref(0)
const activeColumnId = ref<string | null>(null)
/** The header that holds the Tab stop, while the header row is the active position; and the one with focus. */
const activeHeader = ref<string | null>(null)
const focusedHeader = ref<string | null>(null)
/** The active column's place among the visible columns: the first when it is not shown (any more). */
const activeColIndex = computed(() => {
  const i = model.layout.value.findIndex((c) => c.column.id === activeColumnId.value)
  return i < 0 ? 0 : i
})
const activeColumn = computed(() => model.layout.value[activeColIndex.value]?.column ?? null)
/** The active line within block `id`: kept, but never past its last line; 0 in a block column. */
function lineIn(id: string | null): number {
  if (activeColumn.value?.scope !== 'line' || id === null) return 0
  const i = indexById.value.get(id)
  const lines = i === undefined ? 1 : Math.max(1, props.blocks[i]?.lines.length ?? 1)
  return Math.min(activeLine.value, lines - 1)
}
const tabLine = computed(() => lineIn(tabStopId.value))
/** The visible columns whose headers sort (indexes into the layout): none without `onSort`. */
const sortable = computed(() =>
  props.onSort === null || cardMode.value
    ? []
    : model.layout.value.flatMap((c, i) => (c.column.sortKey === undefined ? [] : [i])),
)
const isSortable = (index: number) => sortable.value.includes(index)
const sortedPlace = computed(() => {
  const key = props.sort?.key
  if (key === undefined) return null
  const i = sortable.value.findIndex((ci) => model.layout.value[ci]?.column.sortKey === key)
  return i < 0 ? null : i
})
const sortOf = (column: TableColumn<B, L>) =>
  props.onSort !== null && column.sortKey !== undefined && column.sortKey === props.sort?.key
    ? props.sort.direction
    : null

/** The edit under way: the cell (its block is the active one), what the editor starts with, and the cell's text. */
interface Editing {
  readonly blockId: string
  readonly line: number
  readonly columnId: string
  readonly start: string
  readonly selectAll: boolean
  readonly original: string
  readonly scope: 'block' | 'line'
  /** The block's line count when the edit began. */
  readonly lineCount: number
}
const editing = shallowRef<Editing | null>(null)

// --- Selection -------------------------------------------------------------------------------------------------
const selection = shallowRef<Selection>(emptySelection(props.readKey))
const status = ref('')
function setSelection(next: Selection): void {
  selection.value = next
  status.value = ''
  emit('selectionChange', next)
}
watch(
  () => props.readKey,
  (key) => {
    const { selection: next, cleared } = rebind(selection.value, key)
    if (next === selection.value) return
    setSelection(next)
    if (cleared) status.value = 'Selection cleared: the filter changed.'
  },
)

// --- Virtualization --------------------------------------------------------------------------------------------
const headHeight = ref(0)
let headObserver: ResizeObserver | null = null
let headFrame: number | null = null
// A new header height (the font arriving, a resize) reaches the table in the next frame, never inside the observer's
// own delivery: it moves every drawn block (the virtualizer's padding), and redrawing observed blocks there is what
// WebKit reports as "ResizeObserver loop completed with undelivered notifications" (S0224 verifier F1, BL-0403).
function cancelHeadFrame(): void {
  if (headFrame !== null) cancelAnimationFrame(headFrame)
  headFrame = null
}
watch(head, (el) => {
  headObserver?.disconnect()
  cancelHeadFrame()
  // S0249: card mode draws no header row
  if (el === null) headHeight.value = 0
  if (el === null || typeof ResizeObserver === 'undefined') return
  headObserver = new ResizeObserver(() => {
    cancelHeadFrame()
    headFrame = requestAnimationFrame(() => {
      headFrame = null
      headHeight.value = el.offsetHeight
    })
  })
  headObserver.observe(el)
  headHeight.value = el.offsetHeight
})
onBeforeUnmount(() => {
  headObserver?.disconnect()
  cancelHeadFrame()
})

/** The place the table keeps (S1032, BL-1076; `anchor.ts`): the row at the top of the view, noted at every scroll and
 * after every check; null until rows are drawn there. Read by the range (the row is always drawn) and the checks. */
let place: Place | null = null

const virtualizer = useVirtualizer<HTMLElement, HTMLElement>(
  computed(() => {
    const blocks = shown.value
    const line = LINE_PX[density.value]
    const headAt = heads.value
    const card = cardLines.value
    const sizeOf = (i: number): number => {
      const head = headAt[i] == null ? 0 : HEAD_PX
      if (card !== null) return head + card.length * CARD_LINE_PX + CARD_PADDING_PX
      return head + Math.max(1, blocks[i]?.lines.length ?? 1) * line + 1
    }
    // The block holding the Tab stop (the active one, else the first) is always drawn: scrolling never removes the
    // table's one Tab stop or the focused cell (1.19, P4).
    const pinned = tabStopId.value === null ? null : (indexById.value.get(tabStopId.value) ?? null)
    // the block being edited is always drawn too (B.1.4): it is the active one, pinned here by name as well
    const edited = editing.value === null ? null : (indexById.value.get(editing.value.blockId) ?? null)
    // S1032: the row the table keeps at the top of the view is drawn too, so its move is measured on the page
    return {
      count: blocks.length,
      getScrollElement: () => scroller.value,
      estimateSize: sizeOf,
      getItemKey: (i: number) => blocks[i]?.id ?? i,
      overscan: OVERSCAN,
      // A measured height arrives in the next frame, not inside the ResizeObserver's own delivery: redrawing there
      // resizes observed blocks again, which WebKit reports as "ResizeObserver loop completed with undelivered
      // notifications" (seen at 10,000 blocks while scrolling).
      useAnimationFrameWithResizeObserver: true,
      paddingStart: headHeight.value,
      scrollPaddingStart: headHeight.value,
      // S1032 (BL-1076): the virtualizer never moves the view; the table keeps its place (`anchor.ts`, below)
      ...STILL,
      rangeExtractor: (range: Range) => {
        const start = Math.max(0, range.startIndex - range.overscan)
        const end = Math.min(range.count - 1, range.endIndex + range.overscan)
        const out = new Set<number>()
        for (let i = start; i <= end; i++) out.add(i)
        // read as the range is drawn (a plain variable: the range is worked out again whenever the blocks change)
        const kept = place === null ? null : (indexById.value.get(place.id) ?? null)
        for (const p of [pinned, edited, kept]) if (p !== null && p < range.count) out.add(p)
        return [...out].sort((a, b) => a - b)
      },
    }
  }),
)
/** The drawn blocks in index order, each with the empty space to leave above it (the pinned block can sit far away). */
const drawn = computed(() => {
  const out: { entry: TableBlock<B, L>; index: number; gap: number }[] = []
  let end = headHeight.value
  for (const item of virtualizer.value.getVirtualItems()) {
    const entry = shown.value[item.index]
    if (entry === undefined) continue
    out.push({ entry, index: item.index, gap: Math.max(0, item.start - end) })
    end = item.end
  }
  return out
})
const bottomGap = computed(() => {
  const items = virtualizer.value.getVirtualItems()
  const end = items.at(-1)?.end ?? headHeight.value
  return Math.max(0, virtualizer.value.getTotalSize() - end)
})
// --- Paging (S0226) ----------------------------------------------------------------------------------------------
// Ask for the next (previous) page when the rows in view come within the overscan of the last (first) loaded block,
// once that end is idle and nothing is read; a failed end waits for its Try again. The wish is checked again in the
// next frame before it is acted on, at the place the region is scrolled to then (S1032).
// S1032: the blocks in view are found where the region is scrolled now, not from the virtualizer's range: when pages
// leave or come back above, the table scrolls back to its row after the redraw, and the virtualizer hears of that
// scroll only at its scroll event (seen in WebKit: the frame's check read the range at the old place, near the new end,
// asked for another page, and a second page left at the top; P7's Home then found row 201 first).
function wantedEnd(): 'next' | 'previous' | null {
  const p = props.paging
  const v = virtualizer.value
  const el = scroller.value
  const count = shown.value.length
  if (p === null || v.range === null || el === null || count === 0 || p.busy) return null
  const first = v.getVirtualItemForOffset(el.scrollTop)?.index ?? 0
  const last = v.getVirtualItemForOffset(el.scrollTop + el.clientHeight)?.index ?? count - 1
  if (p.hasNext && p.next === 'idle' && last >= count - 1 - OVERSCAN) return 'next'
  if (p.hasPrevious && p.previous === 'idle' && first <= OVERSCAN) return 'previous'
  return null
}
let endFrame: number | null = null
watch(
  wantedEnd,
  (end) => {
    if (end === null || endFrame !== null) return
    endFrame = requestAnimationFrame(() => {
      endFrame = null
      const now = wantedEnd()
      if (now === 'next') props.paging?.loadNext()
      else if (now === 'previous') props.paging?.loadPrevious()
    })
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  if (endFrame !== null) cancelAnimationFrame(endFrame)
})
const endState = (end: 'next' | 'previous') => {
  const p = props.paging
  return p === null || kind.value !== 'data' ? 'idle' : end === 'next' ? p.next : p.previous
}
/** Try again at an end. The button goes while the page is read ("Loading more…"), so focus, if it was on it, goes to
 * the table's active cell once it has gone: a keyboard user goes on from the rows, never from the page's body (INV-33;
 * verifier F4). */
const refocusAfter = ref<'next' | 'previous' | null>(null)
function retryEnd(end: 'next' | 'previous', e?: Event): void {
  const button = e?.currentTarget
  refocusAfter.value = button instanceof HTMLElement && document.activeElement === button ? end : null
  if (end === 'next') props.paging?.loadNext()
  else props.paging?.loadPrevious()
}
watch(
  () => (refocusAfter.value === null ? null : endState(refocusAfter.value)),
  (state) => {
    if (state === null || state === 'failed') return
    refocusAfter.value = null
    if (document.activeElement === null || document.activeElement === document.body)
      activeCell()?.focus({ preventScroll: true })
  },
  { flush: 'post' },
)

// The virtualizer's instance never changes (the adapter triggers its ref on every change). A block's `<tbody>` calls
// `measure` while it is drawn, inside that block's render, so reading the ref there would make every drawn block
// redraw on every scroll or key (P3); the instance is read once.
const instance = virtualizer.value
// S1032 (BL-1076): the virtualizer never moves the view for a block's size change (`anchor.ts` `neverAdjust`)
instance.shouldAdjustScrollPositionOnItemSizeChange = neverAdjust
// S1032: the virtualizer measures a drawn block when the block hands it its `<tbody>`, and while one of its scroll commands
// is under way it measures at once. Vue hands a block's element over in the middle of a redraw (a function ref), where
// some blocks are already gone and the spacers not yet resized: the layout that measurement forces is briefly short,
// and the browser clamps the region's scroll position to it (seen: End wrote 9236, the next redraw left 0, and the
// virtualizer took the clamp for the user's scroll and dropped End). The library's own size correction used to write
// the position back as a side effect; with it gone (`neverAdjust`), the table hands the elements over once the redraw is
// whole, still before the browser paints.
const toMeasure = new Set<HTMLElement | null>()
let measureQueued = false
function measure(el: HTMLElement | null): void {
  toMeasure.add(el)
  if (measureQueued) return
  measureQueued = true
  void nextTick(() => {
    measureQueued = false
    const els = [...toMeasure]
    toMeasure.clear()
    for (const node of els) if (node === null || node.isConnected) instance.measureElement(node)
  })
}

// --- The place (S1032, BL-1076; `anchor.ts`) ------------------------------------------------------------------
// The table notes the row at the top of the view at every scroll and after every check, and after each redraw and each
// change of the table's height scrolls by however far that row moved in the region's content. It reads the drawn
// page, so a size the browser reports late (CI's Linux WebKit) is kept like any other; a scroll the table has not heard
// of yet is a new place and is never undone (a clamp is put back), and while the virtualizer carries out a scroll
// command (a key's `scrollToIndex`) the command owns the view: a write of ours would retire it short of its target
// (S1030's first try lost End that way; S1032's journal, Diagnosis).
/** The drawn blocks, in the region's content, and the view's top edge there (under the sticky header). */
function view(el: HTMLElement): { rows: DrawnRow[]; viewTop: number; scrollTop: number } {
  const scrollTop = el.scrollTop
  const origin = el.getBoundingClientRect().top + el.clientTop - scrollTop
  const rows: DrawnRow[] = []
  for (const body of tableEl.value?.querySelectorAll<HTMLElement>(':scope > tbody[id]') ?? []) {
    if (!body.id.startsWith(prefix)) continue
    const box = body.getBoundingClientRect()
    rows.push({
      id: decodeURIComponent(body.id.slice(prefix.length)),
      top: box.top - origin,
      bottom: box.bottom - origin,
    })
  }
  return { rows, viewTop: scrollTop + headHeight.value, scrollTop }
}
/** Notes the row at the top of the view, or nothing when no drawn row holds the view's top yet. */
function notePlace(el: HTMLElement, seen = view(el)): void {
  const row = rowAtTop(seen.rows, seen.viewTop)
  place =
    row === null
      ? null
      : { id: row.id, top: row.top, scrollTop: seen.scrollTop, pageAbove: props.paging?.hasPrevious === true }
}
// S1032 fix round 1 (verifier F1): a key's command names a block by its index; when the blocks change while it is under
// way (a page arrives or leaves within it: the local server answers in milliseconds), every index shifts and the
// library would bring another block into view (the focused row a page off screen; End ran on into more pages). The
// command follows its block (`followCommand`): read before the redraw, against the old ids; carried out after it,
// over the new layout.
let followed: Command | 'drop' | null = null
watch(
  () => shown.value.map((b) => b.id),
  (next, previous) => {
    followed = followCommand(commandOf(instance), previous, next)
  },
  { flush: 'pre' },
)
/** After a redraw or a change of the table's height: a command that follows its block goes on from its new index;
 * else scrolls by however far the noted row moved, then notes again. */
function keepPlace(): void {
  const el = scroller.value
  if (el === null) return
  const follow = followed
  followed = null
  if (follow === 'drop') instance.cancelScroll()
  else if (follow !== null) {
    instance.scrollToIndex(follow.index, { align: follow.align })
    notePlace(el)
    return
  }
  const seen = view(el)
  const target =
    place === null || commandUnderWay(instance)
      ? null
      : placeTarget(
          place,
          seen.rows.find((r) => r.id === place?.id),
          {
            scrollTop: seen.scrollTop,
            max: el.scrollHeight - el.clientHeight,
            pageAbove: props.paging?.hasPrevious === true,
          },
        )
  if (target === null) {
    notePlace(el, seen)
    return
  }
  el.scrollTop = target
  notePlace(el)
}
onUpdated(keepPlace)
const heightSeen = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(keepPlace)
watch(tableEl, (el, old) => {
  if (old) heightSeen?.unobserve(old)
  if (el) heightSeen?.observe(el)
})
onBeforeUnmount(() => {
  heightSeen?.disconnect()
})

// A new density changes every block's height: the sizes kept for blocks not drawn are estimated again.
watch(density, () => {
  void nextTick(() => {
    instance.measure()
  })
})
// S0249: a switch between the table and the cards redraws every block: the sizes are estimated again, an open ⋯ menu
// closes (its anchor is redrawn; its close handler gives focus back to the row), and focus that was in the table goes
// to the active row's new cell. Read before the DOM changes (`pre`), as the focus restore does.
watch(
  cardMode,
  () => {
    const wasIn = focusInTable() && focusedHeader.value === null
    if (menuOpen.value) menuOpen.value = false
    if (wasIn) void focusSoon(tabStopId.value)
    void nextTick(() => {
      instance.measure()
    })
  },
  { flush: 'pre' },
)

// --- Element ids: each block's `<tbody>` is `<prefix><encoded block id>`, unique when two tables share a page ------
const prefix = `${useId()}-b-`
const domId = (id: string) => `${prefix}${encodeURIComponent(id)}`
/** The id of the block an event happened in, if it is one of this table's loaded blocks. */
function blockOf(target: EventTarget | null): string | null {
  // a group header row belongs to no block: a press, a right-click or focus there does nothing (S0249)
  if (target instanceof Element && target.closest('tr.ft-group') !== null) return null
  const body = target instanceof Element ? target.closest('tbody') : null
  if (body === null || !body.id.startsWith(prefix)) return null
  const id = decodeURIComponent(body.id.slice(prefix.length))
  return indexById.value.has(id) ? id : null
}

// --- Focus -----------------------------------------------------------------------------------------------------
/** Block `id`'s focus cell: its first cell in row mode; in cell mode the active cell (its line kept within the block). */
function cellOf(id: string): HTMLElement | null {
  const body = document.getElementById(domId(id))
  if (body === null) return null
  if (!cellMode) return body.querySelector<HTMLElement>('.ft-cell-focus')
  const line = lineIn(id)
  // the line rows only (a group header row may come first; S0249)
  const row = body.querySelectorAll(':scope > tr.ft-line')[line]
  return row?.querySelector<HTMLElement>(`:scope > td[aria-colindex="${String(activeColIndex.value + 1)}"]`) ?? null
}
const headerCellOf = (index: number) =>
  tableEl.value?.querySelector<HTMLElement>(`thead th[aria-colindex="${String(index + 1)}"]`) ?? null
/** Makes the sortable header at `place` the active position and focuses it. */
async function activateHeader(place: number): Promise<void> {
  const index = sortable.value[place]
  const column = index === undefined ? undefined : model.layout.value[index]?.column
  if (index === undefined || column === undefined) return
  activeHeader.value = column.id
  await nextTick()
  headerCellOf(index)?.focus({ preventScroll: true })
}
/** Makes cell (`index`, `line`, `col`) active, scrolls its block into view and focuses it. */
function activateCell(index: number, line: number, col: number): Promise<void> {
  activeLine.value = line
  activeColumnId.value = model.layout.value[col]?.column.id ?? activeColumnId.value
  return activate(index)
}
/** Focuses block `id`'s cell if it is drawn; whether focus is now there. */
function focusCell(id: string): boolean {
  const cell = cellOf(id)
  cell?.focus({ preventScroll: true })
  // The mark follows real focus (focusin sets it too; this covers an engine that sends no focusin for a script's move).
  const done = cell !== null && document.activeElement === cell
  if (done) focusedId.value = id
  return done
}
/** Makes block `index` active, scrolls it into view (it is drawn: the active block always is) and focuses it. */
async function activate(index: number): Promise<void> {
  const entry = props.blocks[index]
  if (entry === undefined) return
  activeId.value = entry.id
  activeHeader.value = null
  await nextTick()
  virtualizer.value.scrollToIndex(index, { align: 'auto' })
  await nextTick()
  focusCell(entry.id)
}
/** Blocks per screen, for PageUp and PageDown. */
function pageSize(): number {
  const el = scroller.value
  const count = props.blocks.length
  if (el === null || count === 0) return 1
  const average = Math.max(1, (virtualizer.value.getTotalSize() - headHeight.value) / count)
  return Math.max(1, Math.floor((el.clientHeight - headHeight.value) / average))
}

// --- The ⋯ menu (S0233) -----------------------------------------------------------------------------------------
const menuOpen = ref(false)
const menuFor = ref<string | null>(null)
const menuAt = shallowRef<HTMLElement | null>(null)
const labelOf = (block: B) => props.rowLabel?.(block) ?? 'this row'
const menuEntry = computed(() => {
  const i = menuFor.value === null ? undefined : indexById.value.get(menuFor.value)
  return i === undefined ? undefined : props.blocks[i]
})
const menuItems = computed((): readonly RowMenuItem[] =>
  menuEntry.value === undefined ? [] : (props.rowMenu?.(menuEntry.value.block) ?? []),
)
/** Opens the menu on block `id`, which becomes the active block, at its ⋯. */
async function openMenu(id: string): Promise<void> {
  if (props.rowMenu === null) return
  activeId.value = id
  const button = () => document.getElementById(domId(id))?.querySelector<HTMLElement>('.ft-row-actions button') ?? null
  // The ⋯ of a drawn block is in the document already: the menu opens in this task, so a key pressed right after
  // `.` or Shift+F10 reaches the menu, not the row. Else (not yet drawn) after the next render.
  if (button() === null) await nextTick()
  menuAt.value = button()
  menuFor.value = id
  menuOpen.value = true
}
/** A press on a block's ⋯ (a stable function: every block takes it as a prop, P3). */
function pressMenu(id: string): void {
  void openMenu(id)
}
/** The menu closed by Esc or a choice: focus goes back to the row's cell (B.1.5), the neighbour's when its block left
 * the data while it was open (S0224). */
function menuClosed(): void {
  const id = activeId.value
  if (id !== null) void focusSoon(id)
}

// --- Focus restore (S0224; B.1.5, B.1.16 Q2) -------------------------------------------------------------------
/** The region takes focus from a script only, when no block is left to hold it; it is never a Tab stop. */
const regionStop = ref(false)
/** Focus is on a cell of this table or in its ⋯ menu (read before the DOM changes). */
function focusInTable(): boolean {
  const el = document.activeElement
  return menuOpen.value || (el !== null && (tableEl.value?.contains(el) ?? false))
}
/** Focuses block `id`'s cell once it is drawn (the next render or two), or the region when `id` is null. */
async function focusSoon(id: string | null): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await nextTick()
    if (id === null) {
      regionStop.value = true
      await nextTick()
      scroller.value?.focus({ preventScroll: true })
      return
    }
    if (focusCell(id)) return
  }
}
// A `pre` watcher runs before this component's DOM is patched, so the removed block's cell is still in the document
// and `focusInTable` sees where focus was, in every engine.
watch(
  shown,
  (now, before) => {
    const ids = new Set(now.map((b) => b.id))
    // the menu's block left the data (or no block is drawn): the menu closes, and its close handler focuses the cell
    const menuGone = menuFor.value !== null && !ids.has(menuFor.value)
    const old = activeId.value
    const gone = old !== null && !ids.has(old)
    // focus on a header stays there: only a cell's focus follows its block (S0237)
    const wasIn = gone && focusInTable() && focusedHeader.value === null
    if (menuGone) menuOpen.value = false
    // the block being edited left the data, or came back with its lines or the edited value changed (a line added or
    // removed above it: the line index would name another posting; S0237 verifier V2, V3): the edit ends with nothing
    // kept; a cell's focus in the editor goes back to the active cell (its line kept within the block)
    const ended = editing.value !== null && editStale(editing.value, now)
    const editorFocused = ended && focusInTable()
    if (ended) editing.value = null
    if (editorFocused && !gone && old !== null) void focusSoon(old)
    if (!gone) return
    let remapped: string | null = null
    let failure: { error: unknown } | null = null
    if (props.remapFocus !== null) {
      try {
        remapped = props.remapFocus(old)
      } catch (error) {
        failure = { error } // the restore still happens; the page's error is thrown on below
      }
    }
    // S0312: a row hidden because an ancestor closed gives its place to that ancestor (the nearest shown one)
    if (remapped === null && props.tree !== null) remapped = shownAncestor(old, (id) => props.tree?.facts(id), ids)
    const target = restoreTarget(
      before.map((b) => b.id),
      now.map((b) => b.id),
      old,
      remapped,
    )
    activeId.value = target
    if (wasIn) void focusSoon(target)
    if (failure !== null) throw failure.error
  },
  { flush: 'pre' },
)
/** The cell that holds the table's Tab stop (the active block's, after a restore the neighbour's), for a dialog
 * opened from a row to return focus to (`useConfirm`'s `returnFocus`); with no block drawn, the table's region, made
 * focusable for that focus as the table's own restore does (S0224 verifier Q1). */
function activeCell(): HTMLElement | null {
  const id = tabStopId.value
  const cell = id === null ? null : cellOf(id)
  if (cell !== null) return cell
  const region = scroller.value
  if (region === null) return null
  // the dialog focuses it at once, before a render would add the attribute
  regionStop.value = true
  region.setAttribute('tabindex', '-1')
  return region
}

/** The edit no longer names what the user started editing: its block left, or the block's line count or the edited
 * cell's value is not what it was when the edit began. */
function editStale(e: Editing, now: readonly TableBlock<B, L>[]): boolean {
  const entry = now.find((b) => b.id === e.blockId)
  if (entry === undefined) return true
  if (entry.lines.length !== e.lineCount) return true
  const column = props.columns.find((c) => c.id === e.columnId)
  if (column?.editor === undefined) return true
  return column.editor.value(entry.block, e.scope === 'line' ? entry.lines[e.line] : undefined) !== e.original
}

// The active header's column hidden, or the table no longer sorting: the Tab stop goes back to the rows, and focus
// with it when the header had it (S0237 verifier V4: the table kept no Tab stop).
watch(
  sortable,
  () => {
    const id = activeHeader.value
    if (id === null) return
    const still = sortable.value.some((i) => model.layout.value[i]?.column.id === id)
    if (still) return
    const hadFocus = focusedHeader.value === id
    activeHeader.value = null
    focusedHeader.value = null
    if (hadFocus) void focusSoon(tabStopId.value)
  },
  { flush: 'pre' },
)

// A hidden column cannot hold an edit: it ends with nothing kept.
watch(
  () => model.layout.value,
  (layout) => {
    const e = editing.value
    if (e !== null && !layout.some((c) => c.column.id === e.columnId)) editing.value = null
  },
)

// --- The edit (cell mode, S0237) -------------------------------------------------------------------------------
/** Starts editing the active cell: with `text` (a typed character) in place of its text, or its text selected. */
function startEdit(text: string | null): void {
  const index = activeIndex.value
  const entry = index === null ? undefined : props.blocks[index]
  const column = activeColumn.value
  if (entry === undefined || column?.editor === undefined) return
  const line = lineIn(entry.id)
  const original = column.editor.value(entry.block, column.scope === 'line' ? entry.lines[line] : undefined)
  editing.value = {
    blockId: entry.id,
    line,
    columnId: column.id,
    start: text ?? original,
    selectAll: text === null,
    original,
    scope: column.scope,
    lineCount: entry.lines.length,
  }
}
/** The table action an editor's exit moves by (Enter down, Tab right, Shift+Tab left). */
const EXIT_MOVE: Record<'down' | 'right' | 'left', KeyAction> = {
  down: KEYS.table.down,
  right: KEYS.table.right,
  left: KEYS.table.left,
}
/** The editor ended (a stable function: every block takes it, P3). The move is made first, so a page whose
 * `onCommit` throws still finds the table moved on; the error goes on to Vue's handler. */
function editDone(how: EditorExit | 'blur', value: string): void {
  const e = editing.value
  if (e === null) return
  editing.value = null
  if (how === 'cancel') void focusSoon(e.blockId)
  else if (how !== 'blur') {
    const effect = gridEffect(EXIT_MOVE[how], null, keyState(null))
    if (effect?.kind === 'cell') void activateCell(effect.to, effect.line, effect.col)
    else void focusSoon(e.blockId)
  }
  if (how !== 'cancel' && value !== e.original)
    props.onCommit?.({ blockId: e.blockId, line: e.scope === 'line' ? e.line : null, columnId: e.columnId, value })
}

// --- The header checkbox (v0.3's 5.2) and ⌘A ------------------------------------------------------------------
const header = computed(() => headerState(selection.value, order.value))
function onHeaderPress(): void {
  setSelection(headerPress(selection.value, order.value))
  const id = tabStopId.value
  if (id !== null)
    void nextTick(() => {
      focusCell(id)
    })
}

// --- The page's keys and the `?` group "This table" (O4) -------------------------------------------------------
/** Every key the table and its editor read, whatever their options: a page key may take none of them (O4). */
const TABLE_CHORDS: readonly KeyChord[] = [...Object.values(KEYS.table), ...Object.values(KEYS.editor)].flatMap(
  (a: KeyAction) => a.chords,
)
/** The page's keys this table accepts: in development and tests a key equal to a table key or a shell chord throws;
 * a shipped build says so in the console and leaves that key out (the table's or the shell's meaning stays). */
const pageKeys = computed((): readonly PageKey<B>[] => {
  const shell = registry?.chords ?? []
  const problems = pageKeyProblems(props.keys, TABLE_CHORDS, shell, port.apple)
  if (problems.length === 0) return props.keys
  const text = `DataTable: ${problems.join('; ')}`
  if (import.meta.env.DEV) throw new Error(text)
  console.error(text)
  return keepAccepted(props.keys, TABLE_CHORDS, shell)
})
// refused at mount, not at the first key press
watch(pageKeys, () => undefined, { immediate: true })
useKeyGroup(() => {
  const T = KEYS.table
  const E = KEYS.editor
  const k = (...actions: KeyAction[]) => actions.map((a) => keysText(a, port.apple)).join(' ')
  const rows = cellMode
    ? [
        { what: 'Move by line or row', keys: k(T.up, T.down) },
        { what: 'Previous or next column', keys: k(T.left, T.right) },
        { what: 'First or last column', keys: k(T.home, T.end) },
        { what: 'First or last row', keys: k(T.first_row, T.last_row) },
        { what: 'One screen up or down', keys: k(T.page_up, T.page_down) },
        { what: 'Edit the cell', keys: `${k(T.enter, T.edit)}, or type` },
        { what: 'In a cell: keep and move down, right or left; cancel', keys: k(E.down, E.right, E.left, E.cancel) },
      ]
    : [
        { what: 'Previous or next row', keys: k(T.up, T.down) },
        { what: 'First or last row', keys: k(T.home, T.end, T.first_row, T.last_row) },
        { what: 'One screen up or down', keys: k(T.page_up, T.page_down) },
      ]
  if (sortable.value.length > 0)
    rows.push({ what: 'Sort by a column (↑ from the first row to the headers; again reverses)', keys: k(T.enter) })
  if (props.onOpen !== null && !cellMode) rows.push({ what: props.openWords, keys: k(T.enter) })
  // S0313: a tree's keys
  if (props.tree !== null)
    rows.push(
      { what: 'Open the row, or go to its first row inside', keys: k(T.right) },
      { what: 'Close the row, or go to the row it is in', keys: k(T.left) },
      { what: T.expand_siblings.words, keys: k(T.expand_siblings) },
      { what: T.collapse_all.words, keys: k(T.collapse_all) },
      { what: 'Go to the next row starting with a letter', keys: 'a letter' },
    )
  if (props.selectable)
    rows.push(
      { what: T.select.words, keys: k(T.select) },
      { what: 'Extend the selection', keys: k(T.extend_up, T.extend_down) },
      { what: T.select_all.words, keys: k(T.select_all) },
      { what: T.clear.words, keys: k(T.clear) },
    )
  rows.push({ what: T.copy.words, keys: k(T.copy) })
  if (props.focusFilter !== null) rows.push({ what: T.filter.words, keys: k(T.filter) })
  if (hasMenu.value) rows.push({ what: T.menu.words, keys: k(T.menu) })
  for (const p of pageKeys.value) rows.push({ what: p.label, keys: chordText(p.key, port.apple) })
  return { name: props.keysTitle, rows }
})

// --- Keys and pointer ------------------------------------------------------------------------------------------
async function copy(): Promise<void> {
  const plan = copyPlan(
    props.blocks,
    selection.value,
    activeId.value,
    props.total,
    props.noun,
    props.nounOf ?? undefined,
  )
  if (plan === null) return
  const ok = await copyText(tsv(copyColumns.value, plan.blocks))
  if (ok) showToast({ tone: 'info', title: plan.copied })
  else showToast({ tone: 'error', title: COPY_REFUSED })
}
function run(effect: RowEffect): void {
  const active = activeIndex.value
  const activeEntry = active === null ? undefined : props.blocks[active]
  switch (effect.kind) {
    case 'move':
      activeLine.value = 0
      void activate(effect.to)
      return
    case 'cell':
      void activateCell(effect.to, effect.line, effect.col)
      return
    case 'header':
      void activateHeader(effect.to)
      return
    case 'sort':
      sortBy(activeHeader.value)
      return
    case 'edit':
      startEdit(effect.text)
      return
    case 'extend': {
      activeLine.value = 0
      const from = activeEntry ?? props.blocks[0]
      const to = props.blocks[effect.to]
      if (from !== undefined && to !== undefined) setSelection(extend(selection.value, order.value, from.id, to.id))
      void activate(effect.to)
      return
    }
    case 'toggle':
      if (activeEntry !== undefined) setSelection(toggle(selection.value, activeEntry.id))
      return
    case 'clear':
      setSelection(clear(selection.value))
      return
    case 'open':
      if (activeEntry !== undefined) props.onOpen?.(activeEntry.block)
      return
    case 'copy':
      void copy()
      return
    case 'filter':
      props.focusFilter?.()
      return
    case 'menu':
      if (activeEntry !== undefined) void openMenu(activeEntry.id)
      return
    case 'selectAll':
      setSelection(selectLoaded(selection.value, order.value))
      return
    // S0313: a tree's keys
    case 'expand':
    case 'collapse':
      if (activeEntry !== undefined) props.tree?.setExpanded(activeEntry.id, effect.kind === 'expand')
      return
    case 'expandSiblings':
      if (activeEntry !== undefined) props.tree?.expandSiblings(activeEntry.id)
      return
    case 'collapseAll':
      props.tree?.collapseAll()
      return
    case 'find': {
      const tree = props.tree
      if (tree === null) return
      const to = nextMatch(
        props.blocks.map((b) => tree.name(b.id)),
        active,
        effect.text,
      )
      if (to !== null) void activate(to)
      return
    }
  }
}
/** Asks the page for the next sort by column `id`'s key (the server sorts). */
function sortBy(id: string | null): void {
  const column = model.layout.value.find((c) => c.column.id === id)?.column
  if (column?.sortKey === undefined || props.onSort === null) return
  props.onSort(nextSort(props.sort, column.sortKey, column.firstSort))
}
/** The table's position for the key map. */
function keyState(e: KeyboardEvent | null): RowState {
  const headerIndex =
    activeHeader.value === null ? -1 : model.layout.value.findIndex((c) => c.column.id === activeHeader.value)
  const place = sortable.value.indexOf(headerIndex)
  const index = activeIndex.value
  const cell: CellState | null =
    cellMode && index !== null
      ? {
          line: lineIn(activeId.value),
          col: activeColIndex.value,
          columns: model.layout.value.map((c) => ({ scope: c.column.scope, editable: c.column.editor !== undefined })),
          lines: (i) => Math.max(1, props.blocks[i]?.lines.length ?? 1),
        }
      : null
  return {
    active: index,
    count: props.blocks.length,
    page: e === null ? 1 : pageSize(),
    selectable: props.selectable,
    hasSelection: props.selectable && !isEmpty(selection.value, props.total),
    canFilter: props.focusFilter !== null,
    canOpen: props.onOpen !== null,
    canMenu: hasMenu.value,
    sortable: sortable.value,
    sorted: sortedPlace.value,
    header: place < 0 ? null : place,
    cell,
    tree: treeKeyState(index),
  }
}
/** S0313: the active tree row's state for the key map; null without a tree (or in cell mode, which a tree refuses). */
function treeKeyState(index: number | null): TreeKeyState | null {
  const tree = props.tree
  if (tree === null || cellMode) return null
  const id = index === null ? null : (props.blocks[index]?.id ?? null)
  const f = id === null ? undefined : tree.facts(id)
  const parent = f?.parentId ?? null
  return { expanded: f?.expanded ?? null, parent: parent === null ? null : (indexById.value.get(parent) ?? null) }
}
/** A page key for this press, if one matches (never while typing or composing). */
function pageKeyFor(e: KeyboardEvent): PageKey<B> | undefined {
  if (e.isComposing || imeKey(e) || isTypingTarget(e.target)) return undefined
  return pageKeys.value.find((k) => matchesChord(k.key, e, port.apple))
}
/** The press is one of the shell's chords with no modifier (`?`, the key list; B.1.5: it works from the table). */
function shellPlainKey(e: KeyboardEvent): boolean {
  if (pressIs(KEYS.shell.help, e, port.apple)) return true
  return (registry?.chords ?? []).some((c) => c.mod !== true && c.alt !== true && matchesChord(c, e, port.apple))
}
function onKeydown(e: KeyboardEvent): void {
  if (e.defaultPrevented) return
  // S1046: a page that takes Esc first (⌥U's search), never while typing or composing
  if (
    props.escapeFirst !== null &&
    !e.isComposing &&
    !imeKey(e) &&
    !isTypingTarget(e.target) &&
    pressIs(KEYS.table.clear, e, port.apple) &&
    props.escapeFirst()
  ) {
    e.preventDefault()
    return
  }
  const page = pageKeyFor(e)
  const effect = gridKey(
    {
      ...pressFacts(e),
      isComposing: e.isComposing || imeKey(e),
      inField: isTypingTarget(e.target),
      shellKey: shellPlainKey(e),
    },
    keyState(e),
    port.apple,
  )
  if (effect === null) {
    if (page === undefined) return
    e.preventDefault()
    const i = activeHeader.value === null ? activeIndex.value : null
    page.run({ block: i === null ? null : (props.blocks[i]?.block ?? null), selection: selection.value })
    return
  }
  // ⌘C is left to the browser when the user selected text in the table (it copies that text), and when there is
  // nothing to copy.
  if (
    effect.kind === 'copy' &&
    (textSelected() ||
      copyPlan(props.blocks, selection.value, activeId.value, props.total, props.noun, props.nounOf ?? undefined) ===
        null)
  )
    return
  e.preventDefault()
  run(effect)
}
/** The user has selected text inside this table (a drag or a double click). */
function textSelected(): boolean {
  const s = window.getSelection()
  const table = tableEl.value
  if (s === null || s.isCollapsed || s.toString() === '' || table === null) return false
  return s.anchorNode !== null && table.contains(s.anchorNode)
}
/** The active block when a press began: focus moves on the press, before the click, so a Shift-click extends from the
 * block that was active before it. */
let activeAtPress: string | null = null
function onPointerdown(): void {
  activeAtPress = activeId.value
}
function onClick(e: MouseEvent): void {
  const id = blockOf(e.target)
  // a press inside the editor is the editor's (a double click there selects a word; it starts no new edit)
  if (id === null || isTypingTarget(e.target)) return
  // S0312: a press on a tree row's chevron opens or closes it (the row becomes the active one below)
  if (props.tree !== null && e.target instanceof Element && e.target.closest('.ft-tree-toggle') !== null)
    props.tree.toggle(id)
  if (e.target instanceof Element && e.target.closest('.ft-row-actions') !== null) {
    // the ⋯ opens the menu itself (`openMenu`, from the block)
    activeAtPress = null
    return
  }
  if (props.selectable && e.target instanceof Element && e.target.closest('.ft-cell-select') !== null) {
    const from = activeAtPress ?? activeId.value
    if (e.shiftKey && from !== null) setSelection(extend(selection.value, order.value, from, id))
    else setSelection(toggle(selection.value, id))
  }
  activeAtPress = null
  activeId.value = id
  activeHeader.value = null
  if (cellMode) cellFrom(e.target)
  // A press that selected text keeps it: focus is not moved, so the selection stays for ⌘C.
  if (textSelected()) return
  // a double click edits the cell (cell mode; `click` with its count, EP-31); the editor takes focus itself
  if (cellMode && e.detail === 2 && activeColumn.value?.editor !== undefined) {
    startEdit(null)
    return
  }
  void nextTick(() => {
    // an edit started meanwhile (the second press of a double click) keeps its editor's focus
    if (editing.value === null) focusCell(id)
  })
}
/** Cell mode: the cell an event happened in becomes the active cell (its line and column). */
function cellFrom(target: EventTarget | null): void {
  const td = target instanceof Element ? target.closest('td') : null
  const tr = td === null ? null : td.closest('tr')
  const body = tr === null ? null : tr.closest('tbody')
  if (td === null || tr === null || body === null) return
  const column = model.layout.value[Number(td.getAttribute('aria-colindex')) - 1]?.column
  if (column === undefined) return // the ⋯ cell
  activeColumnId.value = column.id
  activeLine.value = column.scope === 'line' ? [...body.querySelectorAll(':scope > tr.ft-line')].indexOf(tr) : 0
}
/** A press on a header: a sortable one becomes the active position and sorts; a press on its grip does not. */
function onHeaderClick(e: MouseEvent, index: number): void {
  if (!isSortable(index) || (e.target instanceof Element && e.target.closest('.ft-grip') !== null)) return
  const id = model.layout.value[index]?.column.id ?? null
  activeHeader.value = id
  headerCellOf(index)?.focus({ preventScroll: true })
  sortBy(id)
}
/** The header cell's ring when it holds focus (the active cell's look, board 1's `.foc`), with its sticky offset. */
function headerStyle(id: string, left: number | null): Record<string, string> | undefined {
  const style: Record<string, string> = {}
  if (left !== null) style['left'] = `${String(left)}px`
  if (focusedHeader.value === id)
    style['box-shadow'] = 'inset 0 0 0 2px color-mix(in oklab, var(--ring) 55%, transparent)'
  return Object.keys(style).length > 0 ? style : undefined
}
function onContextmenu(e: MouseEvent): void {
  // A right-click on a row (or the keyboard's menu key on its cell) opens the row's menu instead of the browser's.
  const id = blockOf(e.target)
  if (id === null || props.rowMenu === null) return
  e.preventDefault()
  void openMenu(id)
}
function onFocusin(e: FocusEvent): void {
  // Focus that arrives on a block's cell by any way (Tab, a click, a screen reader's own move) makes it active; on a
  // sortable header, that header (S0237).
  const header = sortHeaderOf(e.target)
  focusedHeader.value = header
  if (header !== null) {
    activeHeader.value = header
    focusedId.value = null
    return
  }
  const id = blockOf(e.target)
  if (id !== null) {
    activeId.value = id
    activeHeader.value = null
    if (cellMode) cellFrom(e.target)
  }
  focusedId.value = id
}
function onFocusout(e: FocusEvent): void {
  // Focus leaving for somewhere outside a block of this table unmarks the row.
  if (blockOf(e.relatedTarget) === null) focusedId.value = null
  if (sortHeaderOf(e.relatedTarget) === null) focusedHeader.value = null
}
/** The id of the sortable header an event happened on, if it is one of this table's. */
function sortHeaderOf(target: EventTarget | null): string | null {
  const th = target instanceof Element ? target.closest('th') : null
  if (th === null || th.closest('table') !== tableEl.value) return null
  const index = Number(th.getAttribute('aria-colindex')) - 1
  return isSortable(index) ? (model.layout.value[index]?.column.id ?? null) : null
}

const showing = computed(() => {
  const c = props.counted
  if (c === null) {
    const x = formatCount(props.blocks.length)
    return props.total === null ? `Showing ${x}` : `Showing ${x} of ${formatCount(props.total)}`
  }
  const shown = props.blocks.filter((b) => c.counts(b.block)).length
  const noun = (c.total ?? shown) === 1 ? c.noun.one : c.noun.other
  const x = formatCount(shown)
  return c.total === null ? `Showing ${x} ${noun}` : `Showing ${x} of ${formatCount(c.total)} ${noun}`
})
const selectedOf = (id: string) => props.selectable && isSelected(selection.value, id)
const SKELETON_ROWS = 5

// --- Rows that arrive in front (S1027, BL-1067) ------------------------------------------------------------------
/** How many blocks came in front while the view was not at its very top, since it last was. */
const newAbove = shallowRef(0)
/** A new read began: its first blocks (after a placeholder of the old read's) are never "new". */
let newRead = false
watch(
  () => props.readKey,
  () => {
    newAbove.value = 0
    newRead = true
  },
  { flush: 'pre' },
)
watch(
  () => [shown.value.map((b) => b.id), props.paging?.hasPrevious === true] as const,
  ([next, pageAbove], [previous, pageAboveBefore]) => {
    const fresh = newRead
    newRead = false
    const el = scroller.value
    // a page that came back at the top (one was above until now) is no news
    if (fresh || pageAboveBefore || el === null || atVeryTop(el.scrollTop, pageAbove)) return
    newAbove.value += arrivedInFront(previous, next)
  },
  { flush: 'pre' },
)
function onScroll(): void {
  const el = scroller.value
  if (el !== null) notePlace(el)
  if (newAbove.value > 0 && el !== null && atVeryTop(el.scrollTop, props.paging?.hasPrevious === true))
    newAbove.value = 0
}
const newAboveText = computed(() => {
  const n = newAbove.value
  return `${formatCount(n)} new ${n === 1 ? props.noun.one : props.noun.other} ↑`
})
/** The line's press: to the top, focus on the first row. */
async function toNewRows(): Promise<void> {
  newAbove.value = 0
  const el = scroller.value
  if (el !== null) el.scrollTop = 0
  if (props.blocks.length === 0) return
  activeLine.value = 0
  await activate(0)
}

/** Makes the loaded block `id` the active one and focuses it (S0257: the Activity page's ⌥J); false when no loaded
 * block has that id (nothing moves). */
async function activateBlock(id: string): Promise<boolean> {
  const index = indexById.value.get(id)
  if (index === undefined) return false
  activeLine.value = 0
  await activate(index)
  return true
}
/** S1045 (A-transactions TS11): the page's selection bar. "Select all N matching" selects the whole read (S.7), Clear
 * clears it, Copy is ⌘C's copy (the visible button of its key, INV-33). */
function selectAll(): void {
  if (props.selectable) setSelection(selectAllMatching(props.readKey))
}
function clearSelection(): void {
  setSelection(clear(selection.value))
}
/** Fix round 1 (V1): only the blocks `loaded` (the held pages, read again after a ledger change) stay selected. */
function keepLoadedBlocks(loaded: readonly string[]): void {
  const { selection: next, dropped } = keepLoaded(selection.value, loaded)
  if (dropped === 0) return
  const empty = !next.all && next.ids.size === 0
  setSelection(next)
  status.value = empty ? 'Selection cleared: the ledger changed.' : 'Selection updated: the ledger changed.'
}
defineExpose({
  selection,
  activeCell,
  activateBlock,
  selectAll,
  clearSelection,
  copy,
  keepLoaded: keepLoadedBlocks,
})
</script>

<template>
  <div class="flex min-h-0 flex-col gap-2" :class="density === 'compact' ? 'density-compact' : ''">
    <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <slot name="toolbar" />
      <p role="status" aria-live="polite" class="text-muted-foreground">{{ status }}</p>
      <p v-if="props.loadingWords !== null" role="status" class="text-muted-foreground">
        {{ kind === 'loading' ? props.loadingWords : '' }}
      </p>
      <p v-else role="status" class="sr-only">{{ kind === 'loading' ? `Loading ${props.noun.other}…` : '' }}</p>
      <p role="status" aria-live="polite" class="sr-only">{{ columnStatus }}</p>
      <div class="ml-auto flex items-center gap-3">
        <span v-if="kind === 'data'" class="text-muted-foreground">{{ showing }}</span>
        <!-- The column menu (S0225, board 2): beside "Showing", the table's one Tab stop after it -->
        <ColumnMenu
          v-if="props.tableId !== null"
          :entries="columnEntries"
          :density="props.densityToggle ? density : null"
          :apple="port.apple"
          @toggle="onToggleColumn"
          @move="onMoveColumn"
          @resize="onResizeColumn"
          @density="onDensity"
          @reset="live.reset()"
        />
      </div>
    </div>
    <!-- S0226: the first loaded block's end, outside the scroll region (drawing it inside would move the rows) -->
    <div v-if="endState('previous') !== 'idle'" class="text-muted-foreground flex items-center gap-3 px-3.5 text-sm">
      <p role="status">{{ endState('previous') === 'loading' ? 'Loading more…' : 'Could not load more.' }}</p>
      <Button
        v-if="endState('previous') === 'failed'"
        variant="outline"
        size="sm"
        @click="retryEnd('previous', $event)"
      >
        Try again
      </Button>
    </div>
    <div class="relative flex min-h-0 flex-1 flex-col">
      <!-- E3 "E3a plus a bar" (S0203): a thin bar across the card's top while the rows on screen are read again -->
      <div
        v-if="updating"
        role="progressbar"
        :aria-label="`Updating the ${props.noun.other}`"
        class="bg-primary/15 absolute inset-x-0 top-0 z-[6] h-0.75 overflow-hidden rounded-t-xl"
      >
        <div class="bg-primary motion-safe:animate-reread h-full w-1/3" />
      </div>
      <!-- S1027 (BL-1067): rows that came in front while the view was scrolled down; before the rows in Tab order -->
      <div
        v-if="newAbove > 0 && kind === 'data'"
        class="pointer-events-none absolute inset-x-0 z-[6] flex justify-center"
        :style="{ top: `${String(headHeight + 8)}px` }"
      >
        <Button
          size="sm"
          class="shadow-card pointer-events-auto"
          :aria-label="`${newAboveText}, go to the top`"
          @click="toNewRows"
        >
          {{ newAboveText }}
        </Button>
      </div>
      <div
        ref="scroller"
        role="region"
        :aria-label="props.label"
        :aria-busy="kind === 'loading' ? 'true' : undefined"
        :tabindex="regionStop ? -1 : undefined"
        class="relative min-h-0 flex-1 overflow-auto rounded-xl [overflow-anchor:none] focus-visible:outline-2 [&_*]:[overflow-anchor:none]"
        :class="cardMode ? '' : 'bg-card shadow-card'"
        @blur="regionStop = false"
        @scroll.passive="onScroll"
      >
        <!-- S1027 (UX-9): the header row's background across the region's whole width, above the rows, under the
             header's cells (a table narrower than its region left the rows scrolled under it visible beside it) -->
        <div
          v-if="!cardMode && kind === 'data'"
          aria-hidden="true"
          data-slot="ft-table-head"
          class="bg-table-header border-b-card-outline sticky top-0 left-0 z-[3] border-b"
          :style="{ height: `${String(headHeight)}px`, marginBottom: `-${String(headHeight)}px` }"
        />
        <!-- eslint-disable-next-line vuejs-accessibility/interactive-supports-focus, vuejs-accessibility/no-static-element-interactions -- one Tab stop, roving: a cell holds it; the role is grid or treegrid (S0312), bound -->
        <table
          ref="table"
          :role="props.tree === null ? 'grid' : 'treegrid'"
          :aria-label="props.label"
          aria-rowcount="-1"
          :aria-colcount="colCount"
          :aria-multiselectable="props.selectable ? 'true' : undefined"
          class="text-table table-fixed border-separate border-spacing-0"
          :style="{ width: cardMode || kind !== 'data' ? '100%' : `${String(model.width.value + menuWidth)}px` }"
          @keydown="onKeydown"
          @pointerdown="onPointerdown"
          @click="onClick"
          @focusin="onFocusin"
          @focusout="onFocusout"
          @contextmenu="onContextmenu"
        >
          <colgroup v-if="cardMode">
            <col />
          </colgroup>
          <colgroup v-else>
            <col
              v-for="c in model.layout.value"
              :key="c.column.id"
              :style="kind === 'data' ? { width: `${String(c.width)}px` } : undefined"
            />
            <col v-if="hasMenu" :style="{ width: `${String(menuWidth)}px` }" />
          </colgroup>
          <thead v-if="!cardMode" ref="head">
            <tr aria-rowindex="1">
              <!-- A sortable header (S0237) is a focus stop by the keyboard's ↑ from the first row; the table's keydown
                   handles its keys (Enter sorts), so its press needs no key listener of its own. -->
              <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events -- the table's keydown -->
              <th
                v-for="(c, ci) in model.layout.value"
                :key="c.column.id"
                scope="col"
                :aria-colindex="ci + 1"
                :aria-sort="
                  sortOf(c.column) === null ? undefined : sortOf(c.column) === 'asc' ? 'ascending' : 'descending'
                "
                :aria-describedby="sortOf(c.column) === null ? undefined : c.column.sortHelpId"
                :tabindex="isSortable(ci) ? (activeHeader === c.column.id ? 0 : -1) : undefined"
                class="bg-table-header text-table-head border-b-card-outline sticky top-0 overflow-hidden border-b px-2.5 py-2.25 text-left font-medium text-ellipsis whitespace-nowrap first:pl-3.5 last:pr-3.5"
                :class="[
                  c.left === null ? 'z-[4]' : 'z-[5]',
                  c.column.align === 'end' ? 'text-right' : '',
                  props.gridLines === 'ledger' && ci !== model.layout.value.length - 1
                    ? 'border-r-grid-line border-r'
                    : '',
                  sortOf(c.column) === null ? 'text-muted-foreground' : 'text-foreground',
                  isSortable(ci) ? 'cursor-pointer focus:outline-none' : '',
                ]"
                :style="headerStyle(c.column.id, c.left)"
                @click="onHeaderClick($event, ci)"
              >
                <!-- The header checkbox (v0.3's 5.2; S0233): not a Tab stop, ⌘A is its key -->
                <button
                  v-if="c.column.id === SELECT_COLUMN"
                  type="button"
                  role="checkbox"
                  tabindex="-1"
                  :aria-checked="header === 'all' ? 'true' : header === 'some' ? 'mixed' : 'false'"
                  :aria-label="`Select all loaded ${props.noun.other}`"
                  class="border-input bg-card text-primary-foreground inline-flex size-3.75 cursor-pointer items-center justify-center rounded-sm border-[1.5px] align-[-3px] text-[11px] leading-none"
                  :class="header === 'none' ? '' : 'bg-primary border-primary'"
                  @click="onHeaderPress"
                >
                  <span aria-hidden="true">{{ header === 'all' ? '✓' : header === 'some' ? '–' : '' }}</span>
                </button>
                <template v-else
                  >{{ c.column.header
                  }}<span v-if="sortOf(c.column) !== null" aria-hidden="true">
                    {{ sortOf(c.column) === 'asc' ? '↑' : '↓' }}</span
                  ></template
                >
                <!-- The grip (1.11; S0225): drag to resize; not a Tab stop, the column menu's ⌥←/⌥→ is its keyboard
                     path (B.1.4 "Resize") -->
                <span
                  v-if="resizable(c.column)"
                  aria-hidden="true"
                  class="ft-grip absolute inset-y-1.5 right-0 z-[1] flex w-2 cursor-col-resize touch-none justify-end"
                  @pointerdown="onGripDown($event, c.column.id)"
                  @pointermove="onGripMove"
                  @pointerup="onGripEnd"
                  @pointercancel="onGripEnd"
                >
                  <span
                    class="w-0.75 rounded-full"
                    :class="dragging === c.column.id ? 'bg-primary' : 'bg-block-line'"
                  />
                </span>
              </th>
              <th
                v-if="hasMenu"
                scope="col"
                :aria-colindex="colCount"
                class="bg-table-header border-b-card-outline sticky top-0 right-0 z-[5] w-0 border-b p-0"
              >
                <span class="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody v-if="kind === 'loading' && cardMode" aria-hidden="true">
            <tr v-for="r in SKELETON_ROWS" :key="r">
              <td class="px-0.5 pt-0.5 pb-2">
                <span class="bg-muted block h-14 rounded-xl motion-safe:animate-pulse" />
              </td>
            </tr>
          </tbody>
          <tbody v-else-if="kind === 'loading'" aria-hidden="true">
            <tr v-for="r in SKELETON_ROWS" :key="r">
              <td
                v-for="(c, ci) in model.layout.value"
                :key="c.column.id"
                class="py-cell-y border-hairline border-t px-2.5 first:pl-3.5 last:pr-3.5"
              >
                <span
                  class="bg-muted block h-3.5 rounded motion-safe:animate-pulse"
                  :class="ci === 1 ? 'w-2/3' : 'w-1/2'"
                />
              </td>
              <td v-if="hasMenu" class="p-0" />
            </tr>
          </tbody>
          <tbody v-else-if="kind === 'empty'">
            <tr>
              <td :colspan="colCount" class="border-hairline border-t"><slot name="empty" /></td>
            </tr>
          </tbody>
          <template v-for="item in drawn" :key="item.entry.id">
            <tbody v-if="item.gap > 0" role="presentation" aria-hidden="true">
              <tr role="presentation">
                <td :colspan="colCount" class="p-0" :style="{ height: `${String(item.gap)}px` }" />
              </tr>
            </tbody>
            <DataTableBlock
              :entry="item.entry"
              :dom-id="domId(item.entry.id)"
              :measure="measure"
              :columns="model.cells.value"
              :index="item.index"
              :row-index="rowIndexes[item.index] ?? 1"
              :selected="selectedOf(item.entry.id)"
              :selectable="props.selectable"
              :focusable="tabStopId === item.entry.id && activeHeader === null"
              :focused="focusedId === item.entry.id"
              :ledger="props.gridLines === 'ledger'"
              :actions-label="hasMenu ? labelOf(item.entry.block) : null"
              :row-name="props.rowName === null ? null : props.rowName(item.entry.block)"
              :actions-shown="activeId === item.entry.id || focusedId === item.entry.id"
              :open-menu="pressMenu"
              :cell-mode="cellMode"
              :active-line="cellMode && tabStopId === item.entry.id ? tabLine : -1"
              :active-column="cellMode && tabStopId === item.entry.id ? (activeColumn?.id ?? null) : null"
              :editing="editing !== null && editing.blockId === item.entry.id ? editing : null"
              :edit-done="editDone"
              :group-text="heads[item.index]?.text ?? null"
              :group-spoken="heads[item.index]?.spoken ?? null"
              :col-count="colCount"
              :card-lines="cardLines"
              :tree-level="treeFacts(item.entry.id)?.level ?? null"
              :tree-pos="treeFacts(item.entry.id)?.posInSet ?? null"
              :tree-size="treeFacts(item.entry.id)?.setSize ?? null"
              :tree-expanded="treeFacts(item.entry.id)?.expanded ?? null"
              :tree-step="treeStep"
              :menu-keys="menuKeys"
            />
          </template>
          <tbody v-if="bottomGap > 0" role="presentation" aria-hidden="true">
            <tr role="presentation">
              <td :colspan="colCount" class="p-0" :style="{ height: `${String(bottomGap)}px` }" />
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="kind === 'loading' && slow" role="status" class="text-muted-foreground px-3.5 py-2.5 text-sm">
        {{ STILL_WORKING }}
      </p>
    </div>
    <!-- S0226: the last loaded block's end: "Loading more…", or "Could not load more." with Try again -->
    <div v-if="endState('next') !== 'idle'" class="text-muted-foreground flex items-center gap-3 px-3.5 text-sm">
      <p role="status">{{ endState('next') === 'loading' ? 'Loading more…' : 'Could not load more.' }}</p>
      <Button v-if="endState('next') === 'failed'" variant="outline" size="sm" @click="retryEnd('next', $event)">
        Try again
      </Button>
    </div>
    <RowMenu
      v-if="hasMenu"
      v-model:open="menuOpen"
      :items="menuItems"
      :reference="menuAt"
      :label="menuEntry === undefined ? 'Actions' : `Actions for ${labelOf(menuEntry.block)}`"
      :apple="port.apple"
      @closed="menuClosed"
    />
  </div>
</template>
