<script setup lang="ts" generic="B, L">
// The one table component (D7; shared-layer §6 "DataTable"; A-transactions.md Part B, B.1.4-B.1.5; L9-15): row mode for
// read-only tables, cell mode for the transaction grid. Wiring only (INV-12; S1049, BL-1046): the behaviour is in the
// composables beside it, each with its rules in its header, and in pure modules (`gridKeys`, `selection`, `copy`,
// `anchor`, `tree`, `groups`, `focusRestore`, `tableSettings`):
// - the columns `useTableColumns`, the column menu `useColumnMenu`, the grip `useColumnResize`;
// - the input, its states and misuse `useTableBlocks`; where the table is `useTableCursor`;
// - the cards `useCardLayout`; the sort headers `useSortHeaders`; the selection `useTableSelection`;
// - drawing only what is near the view `useTableVirtual`; paging `useTablePaging`; the view's place `useTablePlace`;
// - focus and its restore `useTableFocus`; the ⋯ menu `useRowMenu`; the edit `useCellEdit`;
// - the keys `useKeyState` and `useTableKeys`; presses `useTablePointer`; rows in front `useNewRows`.
// The composables are called in the order their watchers must run (S1049's journal, Brief): a change that triggers
// several `pre` watchers runs them in the order they were made. The props are `props.ts`'s.
import { provide, useTemplateRef } from 'vue'

import { KEYS } from '../keyActions'
import { keysText, useKeyRegistry } from '../keyGroups'
import { STILL_WORKING } from '../timing'
import { Button } from '../../ui/button'
import { useClipboard } from '../clipboard'
import ColumnMenu from './ColumnMenu.vue'
import DataTableBlock from './DataTableBlock.vue'
import { SELECT_COLUMN } from './probe'
import { TABLE_DEFAULTS, type DataTableProps, type TableProps } from './props'
import RowMenu from './RowMenu.vue'
import type { Selection } from './selection'
import { useTablePort } from './tablePort'
import { useCardLayout } from './useCardLayout'
import { SAVE_ACTIONS } from './editorKeys'
import { useCellEdit } from './useCellEdit'
import { resizable, useColumnMenu } from './useColumnMenu'
import { useColumnResize } from './useColumnResize'
import { useKeyState } from './useKeyState'
import { useNewRows } from './useNewRows'
import { useRowMenu } from './useRowMenu'
import { useSortHeaders } from './useSortHeaders'
import { useTableBlocks } from './useTableBlocks'
import { useTableColumns } from './useTableColumns'
import { useTableCursor } from './useTableCursor'
import { useTableFocus } from './useTableFocus'
import { useTableKeys } from './useTableKeys'
import { useTablePaging } from './useTablePaging'
import { useTablePlace } from './useTablePlace'
import { useTablePointer } from './useTablePointer'
import { useTableSelection } from './useTableSelection'
import { useTableVirtual } from './useTableVirtual'

const props: TableProps<B, L> = withDefaults(defineProps<DataTableProps<B, L>>(), TABLE_DEFAULTS)
defineSlots<{ toolbar(): unknown; empty(): unknown }>()
const emit = defineEmits<{ selectionChange: [selection: Selection] }>()

const SKELETON_ROWS = 5
const port = useTablePort()
const scroller = useTemplateRef<HTMLElement>('scroller')
const head = useTemplateRef<HTMLElement>('head')
const tableEl = useTemplateRef<HTMLElement>('table')
/** S1046 (R2-D1): the ⋯'s key, written for this platform (Shift+F10). */
const menuKeys = keysText(KEYS.table.menu, port.apple)

const columns = useTableColumns(props, port)
const { live, model, density, hasMenu, menuWidth, treeStep } = columns
const columnMenu = useColumnMenu(() => props.columns, live)
const columnStatus = columnMenu.status
const grip = useColumnResize(() => props.columns, live)
const { dragging } = grip
const blocks = useTableBlocks(props)
const { kind, slow, updating, shown, indexById, heads, showing, treeFacts, domId } = blocks
const cursor = useTableCursor(props, indexById, model)
// S1066 (R2-T8): the page's save keys, for an open cell (keep its edit, then `onSave`)
provide(SAVE_ACTIONS, () => (props.onSave === null ? [] : props.saveActions))
const { cellMode, activeId, focusedId, tabStopId, activeHeader, activeColumn, tabLine, editing, menuOpen } = cursor
const cards = useCardLayout(props, scroller, columns, () => heads.value, cellMode)
const { cardMode, cardLines, rowIndexes, colCount } = cards
const sort = useSortHeaders(props, model, cardMode, cursor.focusedHeader)
const { isSortable, sortOf, headerStyle } = sort
const selection = useTableSelection(props, blocks.order, (s) => {
  emit('selectionChange', s)
})
const { status, header, selectedOf } = selection
const virtual = useTableVirtual({
  blocks: () => props.blocks,
  shown,
  indexById,
  density,
  heads,
  cardLines,
  tabStopId,
  editedId: () => editing.value?.blockId ?? null,
  scroller,
  head,
})
const { headHeight, drawn, bottomGap, measure } = virtual
// the focus is made below; Try again's refocus runs only after setup
const paging = useTablePaging(
  () => props.paging,
  kind,
  shown,
  scroller,
  virtual,
  () => {
    focus.activeCell()?.focus({ preventScroll: true })
  },
)
const { endState, retryEnd } = paging
const placeKeeper = useTablePlace(
  shown,
  () => props.paging?.hasPrevious === true,
  scroller,
  tableEl,
  blocks.prefix,
  density,
  virtual,
)
const focus = useTableFocus({ props, cursor, blocks, model, cardMode, sort, virtual, scroller, tableEl })
const { regionStop, onFocusin, onFocusout } = focus
const menu = useRowMenu(props, cursor, blocks, focus)
const { menuAt, menuEntry, menuItems, labelOf, pressMenu, menuClosed } = menu
const keyState = useKeyState({
  props,
  cursor,
  model,
  indexById,
  selection,
  sort,
  hasMenu,
  pageSize: virtual.pageSize,
})
const edit = useCellEdit(props, cursor, model, focus, () => keyState(null))
const { editDone } = edit
const keys = useTableKeys({
  props,
  apple: port.apple,
  registry: useKeyRegistry(),
  copyText: useClipboard(),
  copyColumns: () => columns.copyColumns.value,
  hasMenu: () => hasMenu.value,
  tableEl: () => tableEl.value,
  cursor,
  blocks,
  selection,
  sort,
  focus,
  menu,
  edit,
  keyState,
})
const { onKeydown } = keys
const pointer = useTablePointer({
  props,
  cursor,
  blocks,
  model,
  selection,
  sort,
  focus,
  menu,
  edit,
  tableEl: () => tableEl.value,
})
const { onPointerdown, onClick, onHeaderClick, onContextmenu, onHeaderPress } = pointer
const { newAbove, newAboveText, toNewRows, onScroll } = useNewRows(props, shown, scroller, cursor, focus, placeKeeper)

defineExpose({
  selection: selection.selection,
  activeCell: focus.activeCell,
  activateBlock: focus.activateBlock,
  selectAll: selection.selectAll,
  clearSelection: selection.clearSelection,
  copy: keys.copy,
  keepLoaded: selection.keepLoaded,
  /** S1067: the active block's line (cell mode), for the page's line acts (Remove line); null with none. */
  activeLine: (): number | null => (cursor.activeId.value === null ? null : cursor.lineIn(cursor.activeId.value)),
  /** S1067: the active block's id, or null. */
  activeId: (): string | null => cursor.activeId.value,
  /** S1074 fix round 6 (RT6-2): whether a cell's editor is open (while one is, the page moves no row under it). */
  editing: (): boolean => editing.value !== null,
  /** S1078 (BL-1202, INV-33): the focus to the grid's Tab stop (its active cell; the region with no block left), for a
   * page whose focused control went away. */
  focusActive: (): Promise<void> => focus.focusSoon(cursor.tabStopId.value),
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
          :entries="columnMenu.entries.value"
          :density="props.densityToggle ? density : null"
          :apple="port.apple"
          @toggle="columnMenu.toggle"
          @move="columnMenu.move"
          @resize="columnMenu.resize"
          @density="columnMenu.density"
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
                  @pointerdown="grip.down($event, c.column.id)"
                  @pointermove="grip.move"
                  @pointerup="grip.end"
                  @pointercancel="grip.end"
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
