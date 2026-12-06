<script setup lang="ts" generic="B, L">
// One block of the DataTable (A-transactions.md Part B, B.1.4 "Markup"; inventory 1.1-1.2): its own `<tbody>`, one
// `<tr>` per line; a block column's cell sits on the first line and spans the block's lines (`rowspan`,
// `aria-rowspan`), so virtualization never splits a transaction. A component of its own so that a key press redraws
// no other block (1.21, D5, P3): Vue redraws it only when one of its props changes, and the table passes each block
// the same objects until that block itself changes (the block object, its selected state, whether it holds the Tab
// stop, the column layout). The cells' geometry goes through the CSSOM (`:style`), which the CSP allows.
// S0237, cell mode: every cell is focusable by script (`tabindex="-1"`) and the active cell holds the Tab stop; the
// focused cell carries the ring (board 1's `.foc`), not the whole-row mark, which is row mode's; the cell being edited
// draws the plain text editor (`CellEditor`) in place of its content. Only the active block gets the active cell and
// the edit (the others get the same `-1`, null and null), so a move within a block or an edit redraws only that block.
import { Ellipsis } from '@lucide/vue'
import { computed, inject, onBeforeUpdate, onMounted, watch, type ComponentPublicInstance } from 'vue'

import IconButton from '../IconButton.vue'
import CellEditor from './CellEditor.vue'
import type { EditorExit } from './gridKeys'
import { RENDER_PROBE, SELECT_COLUMN } from './probe'
import type { TableBlock } from './types'
import type { CellLayout } from './useColumnModel'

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
  editDone: (how: EditorExit | 'blur', value: string) => void
}>()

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
const last = computed(() => props.columns.length - 1)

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
    <tr
      v-for="li in lineIndexes"
      :key="li"
      :aria-rowindex="props.rowIndex + li"
      :aria-selected="props.selectable ? (props.selected ? 'true' : 'false') : undefined"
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
          <CellEditor
            v-else-if="props.editing !== null && editsHere(li, layout)"
            :start="props.editing.start"
            :select-all="props.editing.selectAll"
            :label="layout.column.header"
            :done="props.editDone"
          />
          <component :is="layout.column.cell" v-else :block="props.entry.block" :line="props.entry.lines[li]" />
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
          :class="props.actionsShown ? 'visible' : 'invisible group-hover:visible'"
        >
          <IconButton
            size="icon-sm"
            :label="`Actions for ${props.actionsLabel}`"
            shortcut="."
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
