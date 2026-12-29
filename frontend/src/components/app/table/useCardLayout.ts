// The card layout (S0249; S-U2 D7, EP-31, board 3): while the region is narrower than `cards.below` (its own width with
// its scrollbar, read at mount and by a ResizeObserver in the next frame, never inside the observer's delivery,
// BL-0403), each block is one card in one gridcell; row mode only. Also each block's `aria-rowindex` (the header row is
// 1, then the group headers and loaded lines in order; one row per card, BL-0427) and the grid's column count. Split
// from `DataTable.vue` by S1049 (BL-1046), unchanged.
import { computed, onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from 'vue'

import type { CardCells } from './DataTableBlock.vue'
import { firstRowIndexes, type GroupHead } from './groups'
import type { TableProps } from './props'
import type { TableColumns } from './useTableColumns'

export interface CardLayout<B, L> {
  /** Cards are drawn: a row-mode table with a card layout whose region is laid out narrower than its limit. */
  readonly cardMode: ComputedRef<boolean>
  /** The card's lines over the visible columns (a column the column menu hid is left out): the same array while the
   * columns and the layout do not change, so no block redraws for nothing (P3). */
  readonly cardLines: ComputedRef<readonly CardCells<B, L>[] | null>
  readonly rowIndexes: ComputedRef<readonly number[]>
  /** The grid's columns: one in card mode (the card holds its checkbox and ⋯). */
  readonly colCount: ComputedRef<number>
}

export function useCardLayout<B, L>(
  props: TableProps<B, L>,
  scroller: Readonly<Ref<HTMLElement | null>>,
  columns: TableColumns<B, L>,
  heads: () => readonly (GroupHead | null)[],
  /** Cell mode, read at mount. */
  cellMode: boolean,
): CardLayout<B, L> {
  const { model, hasMenu } = columns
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
  const cardMode = computed(() => {
    const cards = props.cards
    return cards !== null && !cellMode && regionWidth.value > 0 && regionWidth.value < cards.below
  })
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
  const rowIndexes = computed(() => firstRowIndexes(props.blocks, heads(), cardMode.value))
  const colCount = computed(() => (cardMode.value ? 1 : model.layout.value.length + (hasMenu.value ? 1 : 0)))
  return { cardMode, cardLines, rowIndexes, colCount }
}
