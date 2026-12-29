// Resize by pointer (S0225; inventory 1.11-1.13, B.1.4 "Resize"): a grip on a resizable header's right edge follows the
// pointer with capture (mouse, pen, touch), the width shown live (`preview`) and stored once, when the drag ends, is
// cancelled, or the table goes, with the width reached (`commit`). A second pointer while a drag is under way is
// ignored (S0225 verifier V3). The keyboard's path is the column menu's stepper (`useColumnMenu`). Split from
// `DataTable.vue` by S1049 (BL-1046), unchanged.
import { onBeforeUnmount, ref, type Ref } from 'vue'

import { resizeColumn, widthOf } from './tableSettings'
import type { TableColumn } from './types'
import type { LiveTableSettings } from './useTableSettings'

export interface ColumnResize {
  /** The column whose grip is being dragged. */
  readonly dragging: Readonly<Ref<string | null>>
  readonly down: (e: PointerEvent, id: string) => void
  readonly move: (e: PointerEvent) => void
  readonly end: (e: PointerEvent) => void
}

export function useColumnResize<B, L>(
  columns: () => readonly TableColumn<B, L>[],
  live: LiveTableSettings,
): ColumnResize {
  const dragging = ref<string | null>(null)
  let drag: { id: string; pointer: number; x: number; start: number } | null = null
  function down(e: PointerEvent, id: string): void {
    const column = columns().find((c) => c.id === id)
    // a second pointer (another finger) while a drag is under way is ignored (S0225 verifier V3)
    if (drag !== null || column === undefined || e.button !== 0 || !(e.currentTarget instanceof HTMLElement)) return
    e.preventDefault() // no text selection, no focus move
    e.currentTarget.setPointerCapture(e.pointerId)
    drag = { id, pointer: e.pointerId, x: e.clientX, start: widthOf(live.settings.value, column) }
    dragging.value = id
  }
  function move(e: PointerEvent): void {
    if (drag === null || e.pointerId !== drag.pointer) return
    live.preview(resizeColumn(live.settings.value, columns(), drag.id, drag.start + e.clientX - drag.x))
  }
  function end(e: PointerEvent): void {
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
  return { dragging, down, move, end }
}
