<script setup lang="ts" generic="B, L">
// One block of the DataTable (A-transactions.md Part B, B.1.4 "Markup"; inventory 1.1-1.2): its own `<tbody>`, one
// `<tr>` per line; a block column's cell sits on the first line and spans the block's lines (`rowspan`,
// `aria-rowspan`), so virtualization never splits a transaction. A component of its own so that a key press redraws
// no other block (1.21, D5, P3): Vue redraws it only when one of its props changes, and the table passes each block
// the same objects until that block itself changes (the block object, its selected state, whether it holds the Tab
// stop, the column layout). The cells' geometry goes through the CSSOM (`:style`), which the CSP allows.
// S0237, cell mode: every cell is focusable by script (`tabindex="-1"`) and the active cell holds the Tab stop; the
// focused cell carries the ring (board 1's `.foc`), not the whole-row mark, which is row mode's; the cell being edited
// draws its column's editor (`CellEditorHost`: the plain text editor, S0237, or S1055's typed ones) in place of its
// content. Only the active block gets the active cell and
// the edit (the others get the same `-1`, null and null), so a move within a block or an edit redraws only that block.
// S1055 round 1 (V4): while a cell of the block is being edited its ⋯ is hidden, so it never covers the editor (the
// last column's picker and its ▾); it returns when the edit ends.
// S0249: a block that starts a run of its group draws the group's header as its rowgroup's first row (`tr.ft-group`, a
// `rowheader` spanning the columns, its label sticky at the region's left edge): measured with the block, never a stop,
// never selected (S-U2 B.4). The line rows carry `ft-line`, so a cell is found among the lines, never counting the header row. In card
// mode (`cardLines`, D7, board 3) the block is one card in one gridcell: the checkbox (selectable) and the ⋯ (a row
// menu) always drawn, then the page's columns line by line; the gridcell holds the Tab stop and the focus ring.
// S0312, tree rows (A-accounts.md MR9): the row carries its treegrid facts, and the first page column (after the
// selection column) draws an indentation of `treeStep` px per level below the first, then a chevron on a parent (`▶`,
// turned down when expanded; `.ft-tree-toggle`, whose press the table reads) or a spacer of the same width on a leaf,
// then the page's cell.
import { ChevronRight, Ellipsis } from '@lucide/vue'
import { computed, inject, onBeforeUpdate, onMounted, watch, type ComponentPublicInstance } from 'vue'

import IconButton from '../IconButton.vue'
import type { PostingChange } from '../editors/postingForm'
import CellEditorHost from './CellEditorHost.vue'
import type { EditorExit } from './gridKeys'
import { RENDER_PROBE, SELECT_COLUMN } from './probe'
import type { TableBlock } from './types'
import type { CellLayout } from './useColumnModel'

/** One line of a card as the table gives it: the visible columns it draws (S0249). */
export interface CardCells<B, L> {
  readonly meta: boolean
  readonly cells: readonly CellLayout<B, L>[]
}

const props = defineProps<{
  entry: TableBlock<B, L>
  /** The `<tbody>`'s element id (the table's prefix and the block's id). */
  domId: string
  /** Called with the `<tbody>` when it is drawn (null when it goes): the virtualizer measures it. */
  measure: (el: HTMLElement | null) => void
  /** The visible columns, without widths: a resize redraws no block (P3; the `<colgroup>` holds the widths). */
  columns: readonly CellLayout<B, L>[]
  /** The block's index among the loaded blocks (the virtualizer measures by it). */
  index: number
  /** `aria-rowindex` of the block's first line (the header row is 1). */
  rowIndex: number
  selected: boolean
  selectable: boolean
  /** This block holds the table's one Tab stop (its first line's first cell). */
  focusable: boolean
  /** Focus is on this block's cell: the whole row is marked (owner, 2026-12-04: "Mark the whole row"). */
  focused: boolean
  ledger: boolean
  /** The row's name for its ⋯ ("Market Hall, 2026-11-29"); null when the table has no row menu (no ⋯ cell). */
  actionsLabel: string | null
  /** The ⋯ shows without hover: the block is the active or the focused one (never hover-only, EP-31). */
  actionsShown: boolean
  /** A press on the ⋯: the table opens this block's menu. */
  openMenu: (id: string) => void
  /** Cell mode (S0237): cells are focusable one by one and the active cell is ringed when focused. */
  cellMode: boolean
  /** The active cell's line (cell mode), -1 when the block holds no active cell. */
  activeLine: number
  /** The active cell's column id (cell mode), null when the block holds no active cell. */
  activeColumn: string | null
  /** The cell being edited in this block, if any (cell mode). */
  editing: { line: number; columnId: string; start: string; selectAll: boolean } | null
  /** The editor's end: the table keeps or cancels the edit and moves. */
  editDone: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
  /** S0249: this block starts a run of its group: the header's shown text ("Added · 3"), else null. */
  groupText: string | null
  /** The header's text for a screen reader ("Added, 3 transactions"). */
  groupSpoken: string | null
  /** How many columns the header row spans (the table's `aria-colcount`). */
  colCount: number
  /** Card mode (S0249): the card's lines; null draws the table's row. */
  cardLines: readonly CardCells<B, L>[] | null
  /** Tree rows (S0312): the row's level (from 1), place among its siblings and their count, and on a parent whether it
   * is expanded (null on a leaf); all null in a table without a tree. */
  treeLevel: number | null
  treePos: number | null
  treeSize: number | null
  treeExpanded: boolean | null
  /** The indentation per level, in CSS px. */
  treeStep: number
  /** The row's accessible name (the table's `rowName`), on its first line; null: named by its cells. */
  rowName?: string | null
  /** S1046 (R2-D1): the ⋯'s key, as written on this platform ("⇧F10"). */
  menuKeys: string
}>()

/** S1046 (R2-D26): the props a cell gets; a column with `focusAware` is also told whether its row has focus (so it can
 * show what a pointer would see on hover). */
function cellBind(li: number, layout: CellLayout<B, L>): Record<string, unknown> {
  const base = { block: props.entry.block, line: props.entry.lines[li] }
  return layout.column.focusAware === true ? { ...base, focused: props.focused } : base
}

// The virtualizer finds a measured element's index in its `data-index` attribute, set here through the DOM (the
// templates' strict typing knows no data attribute), before the element is measured.
let body: HTMLElement | null = null
function bind(el: Element | ComponentPublicInstance | null): void {
  body = el instanceof HTMLElement ? el : null
  body?.setAttribute('data-index', String(props.index))
  props.measure(body)
}
watch(
  () => props.index,
  (index) => body?.setAttribute('data-index', String(index)),
)

const probe = inject(RENDER_PROBE, null)
onMounted(() => probe?.(props.entry.id))
onBeforeUpdate(() => probe?.(props.entry.id))

/** A block draws at least one line (a block with no lines draws its block cells once). */
const lineCount = computed(() => Math.max(1, props.entry.lines.length))
const lineIndexes = computed(() => Array.from({ length: lineCount.value }, (_, i) => i))
/** `aria-rowindex` of line `li` (the group header, when drawn, takes the row before the first line). */
const lineRow = (li: number) => props.rowIndex + li
const last = computed(() => props.columns.length - 1)
/** The column that draws the tree's indentation and chevron: the first page column (S0312). */
const treeColumn = computed(() =>
  props.treeLevel === null ? -1 : props.columns.findIndex((c) => c.column.id !== SELECT_COLUMN),
)
const indentStyle = computed(() => ({ width: `${String(((props.treeLevel ?? 1) - 1) * props.treeStep)}px` }))
const toggleStyle = computed(() => ({ width: `${String(props.treeStep)}px` }))

function cellClass(ci: number, li: number, layout: CellLayout<B, L>): string[] {
  const out = ['py-cell-y align-top [overflow-wrap:anywhere]', ci === 0 ? 'pl-3.5 pr-2.5' : 'px-2.5']
  if (ci === last.value) out.push('pr-3.5')
  out.push(props.selected ? 'bg-row-selected' : 'bg-card')
  out.push('border-t', li === 0 && props.ledger ? 'border-block-line' : 'border-hairline')
  if (props.ledger && ci !== last.value) out.push('border-r border-r-grid-line')
  if (layout.column.align === 'end') out.push('text-right')
  if (layout.left !== null) out.push('sticky z-[1]')
  return out
}

/** The focused row's mark: a 2 px line of the focus ring's colour (`ring` at 55%, the board's) drawn inside the
 * block's outer edge, across all its lines. Each cell draws the sides of the edge it touches: the top on the first
 * line; the bottom on the last line and on a block cell (it spans every line); the left on the first column and the
 * right on the last. Through the CSSOM, as the CSP needs. */
const EDGE = 'color-mix(in oklab, var(--ring) 55%, transparent)'
/** The meta line's items are separated by "·" (board 3), drawn after each drawn item that a drawn item follows (so a
 * wrapped line ends with the dot, never starts with it): an item whose cell draws nothing (a status with nothing to
 * say) takes no separator. */
// written out whole: Tailwind finds a class only as it is written in the source
const SEPARATED = [
  "[&>.ft-card-item:not(:empty):has(~.ft-card-item:not(:empty))]:after:content-['·']",
  '[&>.ft-card-item:not(:empty):has(~.ft-card-item:not(:empty))]:after:ml-1.5',
  '[&>.ft-card-item:not(:empty):has(~.ft-card-item:not(:empty))]:after:text-muted-foreground',
].join(' ')
/** A card's focus ring: the board's 2 px ring around the card while it holds focus. */
const cardStyle = computed(() => (props.focused ? { 'box-shadow': `0 0 0 2px ${EDGE}` } : undefined))
/** In cell mode: this cell is the active one (a block column's cell is its first line's). */
function isActive(li: number, layout: CellLayout<B, L>): boolean {
  if (layout.column.id !== props.activeColumn) return false
  return layout.column.scope === 'block' ? li === 0 : li === props.activeLine
}
function tabindexOf(ci: number, li: number, layout: CellLayout<B, L>): number | undefined {
  if (props.cellMode) return isActive(li, layout) && props.focusable ? 0 : -1
  return ci === 0 && li === 0 ? (props.focusable ? 0 : -1) : undefined
}
function editsHere(li: number, layout: CellLayout<B, L>): boolean {
  const e = props.editing
  if (e === null || e.columnId !== layout.column.id) return false
  return layout.column.scope === 'block' || e.line === li
}
function cellStyle(ci: number, li: number, layout: CellLayout<B, L>): Record<string, string> | undefined {
  const style: Record<string, string> = {}
  if (layout.left !== null) style['left'] = `${String(layout.left)}px`
  if (props.cellMode) {
    // the active cell's ring (board 1's `.foc`), while it holds focus
    if (props.focused && isActive(li, layout) && !editsHere(li, layout)) style['box-shadow'] = `inset 0 0 0 2px ${EDGE}`
  } else if (props.focused) {
    const sides: string[] = []
    if (li === 0) sides.push(`inset 0 2px 0 0 ${EDGE}`)
    if (layout.column.scope === 'block' || li === lineCount.value - 1) sides.push(`inset 0 -2px 0 0 ${EDGE}`)
    if (ci === 0) sides.push(`inset 2px 0 0 0 ${EDGE}`)
    if (ci === last.value) sides.push(`inset -2px 0 0 0 ${EDGE}`)
    if (sides.length > 0) style['box-shadow'] = sides.join(', ')
  }
  return Object.keys(style).length > 0 ? style : undefined
}
</script>

<template>
  <tbody :id="props.domId" :ref="bind" class="group">
    <!-- S0249: the group's header row (S-U2 B.4): a row of the grid, not a stop; the table ignores a press on it -->
    <tr v-if="props.groupText !== null" class="ft-group" :aria-rowindex="props.rowIndex - 1">
      <th
        role="rowheader"
        :colspan="props.colCount"
        aria-colindex="1"
        class="bg-muted text-foreground text-table-head border-block-line border-t p-0 text-left font-semibold"
      >
        <span class="sticky left-0 inline-block py-1.5 pr-2.5 pl-3.5 whitespace-nowrap">
          <span aria-hidden="true">{{ props.groupText }}</span>
          <span class="sr-only">{{ props.groupSpoken }}</span>
        </span>
      </th>
    </tr>
    <!-- S0249, card mode (D7, board 3): the block is one card in one gridcell -->
    <tr
      v-if="props.cardLines !== null"
      class="ft-line"
      :aria-rowindex="lineRow(0)"
      :aria-selected="props.selectable ? (props.selected ? 'true' : 'false') : undefined"
    >
      <td
        role="gridcell"
        aria-colindex="1"
        :tabindex="props.focusable ? 0 : -1"
        class="ft-cell-focus ft-card px-0.5 pt-0.5 pb-2 align-top focus:outline-none"
      >
        <div
          class="shadow-card flex items-start gap-2.5 rounded-xl px-3 py-2.5"
          :class="props.selected ? 'bg-row-selected' : 'bg-card'"
          :style="cardStyle"
        >
          <span
            v-if="props.selectable"
            aria-hidden="true"
            class="ft-cell-select flex size-6 shrink-0 cursor-pointer items-center justify-center"
          >
            <span
              class="border-input bg-card text-primary-foreground inline-flex size-3.75 items-center justify-center rounded-sm border-[1.5px] text-[11px]"
              :class="props.selected ? 'bg-primary border-primary' : ''"
              >{{ props.selected ? '✓' : '' }}</span
            >
          </span>
          <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">
            <div
              v-for="(line, i) in props.cardLines"
              :key="i"
              class="flex flex-wrap items-baseline gap-x-1.5"
              :class="[line.meta ? `ft-card-meta text-table-head ${SEPARATED}` : 'text-table', i > 0 ? 'mt-1' : '']"
            >
              <template v-for="layout in line.cells" :key="layout.column.id">
                <span
                  v-for="li in layout.column.scope === 'line' ? lineIndexes : [0]"
                  :key="li"
                  class="ft-card-item min-w-0"
                  ><component :is="layout.column.cell" v-bind="cellBind(li, layout)"
                /></span>
              </template>
            </div>
          </div>
          <div v-if="props.actionsLabel !== null" class="ft-row-actions shrink-0">
            <IconButton
              size="icon-sm"
              :label="`Actions for ${props.actionsLabel}`"
              :shortcut="props.menuKeys"
              out-of-tab-order
              aria-haspopup="menu"
              @click="props.openMenu(props.entry.id)"
            >
              <Ellipsis aria-hidden="true" />
            </IconButton>
          </div>
        </div>
      </td>
    </tr>
    <tr
      v-for="li in props.cardLines === null ? lineIndexes : []"
      :key="li"
      class="ft-line"
      :aria-rowindex="lineRow(li)"
      :aria-selected="props.selectable ? (props.selected ? 'true' : 'false') : undefined"
      :aria-level="props.treeLevel ?? undefined"
      :aria-posinset="props.treePos ?? undefined"
      :aria-setsize="props.treeSize ?? undefined"
      :aria-expanded="props.treeExpanded === null ? undefined : props.treeExpanded ? 'true' : 'false'"
      :aria-label="li === 0 && props.rowName != null ? props.rowName : undefined"
    >
      <template v-for="(layout, ci) in props.columns" :key="layout.column.id">
        <td
          v-if="layout.column.scope === 'line' || li === 0"
          role="gridcell"
          :rowspan="layout.column.scope === 'block' && lineCount > 1 ? lineCount : undefined"
          :aria-rowspan="layout.column.scope === 'block' && lineCount > 1 ? lineCount : undefined"
          :aria-colindex="ci + 1"
          :tabindex="tabindexOf(ci, li, layout)"
          :class="[
            cellClass(ci, li, layout),
            props.cellMode ? 'focus:outline-none' : '',
            !props.cellMode && ci === 0 && li === 0 ? 'ft-cell-focus focus:outline-none' : '',
            layout.column.id === SELECT_COLUMN ? 'ft-cell-select cursor-pointer' : '',
          ]"
          :style="cellStyle(ci, li, layout)"
        >
          <span
            v-if="layout.column.id === SELECT_COLUMN"
            aria-hidden="true"
            class="border-input bg-card text-primary-foreground inline-flex size-3.75 items-center justify-center rounded-sm border-[1.5px] align-[-3px] text-[11px]"
            :class="props.selected ? 'bg-primary border-primary' : ''"
            >{{ props.selected ? '✓' : '' }}</span
          >
          <CellEditorHost
            v-else-if="props.editing !== null && layout.column.editor !== undefined && editsHere(li, layout)"
            :editor="layout.column.editor"
            :block="props.entry.block"
            :line="layout.column.scope === 'line' ? props.entry.lines[li] : undefined"
            :lines="props.entry.lines"
            :line-index="li"
            :start="props.editing.start"
            :select-all="props.editing.selectAll"
            :label="layout.column.header"
            :done="props.editDone"
          />
          <span v-else-if="ci === treeColumn" class="flex items-start">
            <span class="ft-tree-indent shrink-0" aria-hidden="true" :style="indentStyle" />
            <span
              v-if="props.treeExpanded !== null"
              class="ft-tree-toggle text-muted-foreground flex h-[1lh] shrink-0 cursor-pointer items-center"
              aria-hidden="true"
              :style="toggleStyle"
              ><ChevronRight
                class="size-4 motion-safe:transition-transform"
                :class="props.treeExpanded ? 'rotate-90' : ''"
            /></span>
            <span v-else class="ft-tree-spacer shrink-0" aria-hidden="true" :style="toggleStyle" />
            <span class="min-w-0 flex-1"><component :is="layout.column.cell" v-bind="cellBind(li, layout)" /></span>
          </span>
          <component :is="layout.column.cell" v-else v-bind="cellBind(li, layout)" />
        </td>
      </template>
      <!-- The ⋯ (S0233; B.1.4 "Row actions"): a zero-width cell sticky at the region's right edge, so the button sits
           over the row's visible right edge and no column is added; shown on the active or focused row and on hover. -->
      <td
        v-if="props.actionsLabel !== null && li === 0"
        role="gridcell"
        :rowspan="lineCount > 1 ? lineCount : undefined"
        :aria-rowspan="lineCount > 1 ? lineCount : undefined"
        :aria-colindex="props.columns.length + 1"
        class="ft-row-actions sticky right-0 z-[2] w-0 p-0 align-top"
      >
        <div
          class="absolute top-1.5 right-1.5"
          :class="
            props.editing !== null
              ? 'invisible'
              : props.actionsShown
                ? 'visible'
                : 'invisible group-has-[tr.ft-line:hover]:visible'
          "
        >
          <IconButton
            size="icon-sm"
            :label="`Actions for ${props.actionsLabel}`"
            :shortcut="props.menuKeys"
            out-of-tab-order
            aria-haspopup="menu"
            class="shadow-card"
            :class="props.selected ? 'bg-row-selected' : 'bg-card'"
            @click="props.openMenu(props.entry.id)"
          >
            <Ellipsis aria-hidden="true" />
          </IconButton>
        </div>
      </td>
    </tr>
  </tbody>
</template>
