// The sidebar's edge as a window splitter (CAP-UI-SIDEBAR-RESIZE; INV-33; S0175): drag it with pointer capture and the
// width is stored on release; ←/→ move it by 16 px, Home and End to the ends, Enter or a double click back to the
// default, each stored at once.
import { onBeforeUnmount, onMounted, type Ref } from 'vue'

import { DEFAULT_WIDTH, widthAfterKey, type SidebarWidth } from './sidebarWidth'

export function useSidebarEdge(edge: Ref<HTMLElement | null>, nav: Ref<HTMLElement | null>, width: SidebarWidth): void {
  let dragging = false
  const handlers: [keyof HTMLElementEventMap, (e: Event) => void][] = [
    [
      'pointerdown',
      (e) => {
        const p = e as PointerEvent
        dragging = true
        edge.value?.setPointerCapture(p.pointerId)
        p.preventDefault()
      },
    ],
    [
      'pointermove',
      (e) => {
        if (dragging) width.set((e as PointerEvent).clientX - (nav.value?.getBoundingClientRect().left ?? 0))
      },
    ],
    ['pointerup', end],
    ['pointercancel', end],
    [
      'dblclick',
      () => {
        width.set(DEFAULT_WIDTH)
        width.commit()
      },
    ],
    [
      'keydown',
      (e) => {
        const k = e as KeyboardEvent
        // eslint-disable-next-line ft/keys-through-registry -- native: the window splitter’s keys (← → Home End Enter)
        const next = widthAfterKey(width.px.value, k.key)
        if (next === null) return
        k.preventDefault()
        width.set(next)
        width.commit()
      },
    ],
  ]
  function end(): void {
    if (!dragging) return
    dragging = false
    width.commit()
  }
  onMounted(() => {
    for (const [type, fn] of handlers) edge.value?.addEventListener(type, fn)
  })
  onBeforeUnmount(() => {
    for (const [type, fn] of handlers) edge.value?.removeEventListener(type, fn)
  })
}
