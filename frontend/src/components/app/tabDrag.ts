// Moving a tab by dragging it (S2538; B-boards "Tabs": "Reorder by drag or ⇧← / ⇧→"). Pointer events (EP-31), for a
// mouse or a pen: a finger scrolls the list, and moves a tab from its menu. Nothing moves until the pointer is let go;
// while it drags, `to` says where the tab would stand. The click that ends a drag is not a press on the tab.
import { onScopeDispose, shallowRef, type ShallowRef } from 'vue'

/** How far the pointer goes before a press is a drag, in pixels. */
const THRESHOLD = 6

/** The place the tab at `from` takes when it is let go at `x`, `centres` being the tabs' middles from left to right:
 * it passes each tab whose middle the pointer has passed. */
export function dropIndex(centres: readonly number[], from: number, x: number): number {
  return centres.filter((c, i) => i !== from && c < x).length
}

interface TabDrag {
  /** The tab being dragged and the place it would take, or null. */
  readonly dragging: Readonly<ShallowRef<{ readonly from: number; readonly to: number } | null>>
  start(event: PointerEvent, from: number): void
  /** `click` ended a drag. One sent by a key or a screen reader (its `detail` is 0) never did. */
  endedBy(click: MouseEvent): boolean
}

export function useTabDrag(tabs: () => readonly HTMLElement[], drop: (from: number, to: number) => void): TabDrag {
  const dragging = shallowRef<{ readonly from: number; readonly to: number } | null>(null)
  let stop: (() => void) | null = null
  let dragged = false

  function start(event: PointerEvent, from: number): void {
    dragged = false
    stop?.()
    if (event.button !== 0 || event.pointerType === 'touch') return
    const startX = event.clientX
    const move = (e: PointerEvent) => {
      if (e.pointerId !== event.pointerId) return
      const near = e.clientX > startX - THRESHOLD && e.clientX < startX + THRESHOLD
      if (dragging.value === null && near) return
      const centres = tabs().map((el) => {
        const r = el.getBoundingClientRect()
        return r.left + r.width / 2
      })
      dragging.value = { from, to: dropIndex(centres, from, e.clientX) }
    }
    const end = (e: PointerEvent) => {
      if (e.pointerId !== event.pointerId) return
      const was = dragging.value
      stop?.()
      if (was === null || e.type === 'pointercancel') return
      dragged = true
      if (was.to !== was.from) drop(was.from, was.to)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', end)
    window.addEventListener('pointercancel', end)
    stop = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', end)
      window.removeEventListener('pointercancel', end)
      dragging.value = null
      stop = null
    }
  }
  onScopeDispose(() => stop?.())
  return {
    dragging,
    start,
    endedBy(click) {
      const was = dragged && click.detail > 0
      dragged = false
      return was
    },
  }
}
