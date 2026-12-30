// The DataTable's virtualization (1.17-1.19, D5; one path, EP-30), split from `DataTable.vue` by S1049 (BL-1046),
// unchanged:
// - **Virtualized by block, always:** only the blocks near the view are drawn, with spacer `<tbody>`s before, between
//   and after them; heights are estimated per line (and per group header and card line), then measured; 6 blocks of
//   overscan. **Always drawn:** the block holding the Tab stop (scrolling never removes the table's one Tab stop or the
//   focused cell; 1.19, P4), the block being edited (B.1.4), and the row the table keeps at the top of the view
//   (S1032, `useTablePlace`), so its move is measured on the page.
// - **The header's height** (the virtualizer's padding) reaches the table in the next frame, never inside the
//   observer's own delivery: it moves every drawn block, and redrawing observed blocks there is what WebKit reports as
//   "ResizeObserver loop completed with undelivered notifications" (S0224 verifier F1, BL-0403).
// - **The virtualizer never moves the view** (S1032, BL-1076; `anchor.ts` `STILL`, `neverAdjust`): the place keeper does.
// - **Measuring once a redraw is whole** (S1032): Vue hands a block's element over in the middle of a redraw, where some
//   blocks are already gone and the spacers not yet resized; the layout a measurement forces there is briefly short and
//   the browser clamps the region's scroll position to it (End lost its place). The elements are handed to the
//   virtualizer after the redraw, still before the browser paints.
import { useVirtualizer, type Range, type Virtualizer } from '@tanstack/vue-virtual'
import { computed, nextTick, onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from 'vue'

import { neverAdjust, STILL, type Place } from './anchor'
import type { CardCells } from './DataTableBlock.vue'
import type { GroupHead } from './groups'
import type { Density } from './tableSettings'
import type { TableBlock } from './types'

/** Estimated height of one line: 14 px text at 1.5 with 11 px padding above and below (comfortable), 13.5 px with
 * 6 px (compact, visual-language §10); the virtualizer measures every drawn block anyway. */
const LINE_PX: Record<Density, number> = { comfortable: 44, compact: 33 }
/** Estimated height of a group header row (12.5 px text at 1.5, 6 px padding above and below, a 1 px line) and of a
 * card line (S0249); measured anyway. */
const HEAD_PX = 33
const CARD_LINE_PX = 24
const CARD_PADDING_PX = 30
/** Blocks drawn beyond the view at each end; also how near an end the view comes before the next page is asked for. */
export const OVERSCAN = 6

/** The place the table keeps (S1032, BL-1076; `anchor.ts`): the row at the top of the view, noted at every scroll and
 * after every check; null until rows are drawn there. Read by the range (the row is always drawn) and the checks. */
interface KeptPlace {
  place: Place | null
}

export interface TableVirtual<B, L> {
  readonly headHeight: Readonly<Ref<number>>
  /** The virtualizer, as a ref the adapter triggers on every change (the template's reads). */
  readonly virtualizer: Readonly<Ref<Virtualizer<HTMLElement, HTMLElement>>>
  /** The same instance, read once: a block's render reads it without subscribing (P3). */
  readonly instance: Virtualizer<HTMLElement, HTMLElement>
  readonly kept: KeptPlace
  /** The drawn blocks in index order, each with the empty space to leave above it (a pinned block can sit far away). */
  readonly drawn: ComputedRef<{ entry: TableBlock<B, L>; index: number; gap: number }[]>
  readonly bottomGap: ComputedRef<number>
  /** A block's `<tbody>`, handed to the virtualizer for measuring once the redraw is whole. */
  readonly measure: (el: HTMLElement | null) => void
  /** Blocks per screen, for PageUp and PageDown. */
  readonly pageSize: () => number
}

export interface VirtualInputs<B, L> {
  readonly blocks: () => readonly TableBlock<B, L>[]
  readonly shown: ComputedRef<readonly TableBlock<B, L>[]>
  readonly indexById: ComputedRef<Map<string, number>>
  readonly density: ComputedRef<Density>
  readonly heads: ComputedRef<readonly (GroupHead | null)[]>
  readonly cardLines: ComputedRef<readonly CardCells<B, L>[] | null>
  readonly tabStopId: ComputedRef<string | null>
  /** The block being edited, if any. */
  readonly editedId: () => string | null
  readonly scroller: Readonly<Ref<HTMLElement | null>>
  readonly head: Readonly<Ref<HTMLElement | null>>
}

export function useTableVirtual<B, L>(v: VirtualInputs<B, L>): TableVirtual<B, L> {
  const { shown, indexById, scroller } = v
  const headHeight = ref(0)
  let headObserver: ResizeObserver | null = null
  let headFrame: number | null = null
  function cancelHeadFrame(): void {
    if (headFrame !== null) cancelAnimationFrame(headFrame)
    headFrame = null
  }
  watch(v.head, (el) => {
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

  const kept: KeptPlace = { place: null }
  const virtualizer = useVirtualizer<HTMLElement, HTMLElement>(
    computed(() => {
      const blocks = shown.value
      const line = LINE_PX[v.density.value]
      const headAt = v.heads.value
      const card = v.cardLines.value
      const sizeOf = (i: number): number => {
        const head = headAt[i] == null ? 0 : HEAD_PX
        if (card !== null) return head + card.length * CARD_LINE_PX + CARD_PADDING_PX
        return head + Math.max(1, blocks[i]?.lines.length ?? 1) * line + 1
      }
      const tabStop = v.tabStopId.value
      const pinned = tabStop === null ? null : (indexById.value.get(tabStop) ?? null)
      const editedId = v.editedId()
      const edited = editedId === null ? null : (indexById.value.get(editedId) ?? null)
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
        ...STILL,
        rangeExtractor: (range: Range) => {
          const start = Math.max(0, range.startIndex - range.overscan)
          const end = Math.min(range.count - 1, range.endIndex + range.overscan)
          const out = new Set<number>()
          for (let i = start; i <= end; i++) out.add(i)
          // read as the range is drawn (a plain holder: the range is worked out again whenever the blocks change)
          const place = kept.place
          const keptIndex = place === null ? null : (indexById.value.get(place.id) ?? null)
          for (const p of [pinned, edited, keptIndex]) if (p !== null && p < range.count) out.add(p)
          return [...out].sort((a, b) => a - b)
        },
      }
    }),
  )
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

  // The virtualizer's instance never changes (the adapter triggers its ref on every change). A block's `<tbody>` calls
  // `measure` while it is drawn, inside that block's render, so reading the ref there would make every drawn block
  // redraw on every scroll or key (P3); the instance is read once.
  const instance = virtualizer.value
  // S1032 (BL-1076): the virtualizer never moves the view for a block's size change (`anchor.ts` `neverAdjust`)
  instance.shouldAdjustScrollPositionOnItemSizeChange = neverAdjust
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
  function pageSize(): number {
    const el = scroller.value
    const count = v.blocks().length
    if (el === null || count === 0) return 1
    const average = Math.max(1, (virtualizer.value.getTotalSize() - headHeight.value) / count)
    return Math.max(1, Math.floor((el.clientHeight - headHeight.value) / average))
  }
  return { headHeight, virtualizer, instance, kept, drawn, bottomGap, measure, pageSize }
}
