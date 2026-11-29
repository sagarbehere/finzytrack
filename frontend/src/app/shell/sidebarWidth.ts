// The sidebar's width (CAP-UI-SIDEBAR-RESIZE; S0175): dragged by its edge or moved by the keyboard (INV-33), between
// 200 and 500 px, 240 by default, stored when a drag ends or a key moves it, read back at the next start.
import { readonly, ref, type Ref } from 'vue'

import type { Storage } from '../../platform/storage'

export const MIN_WIDTH = 200
export const MAX_WIDTH = 500
export const DEFAULT_WIDTH = 240
const STEP = 16

export function clampWidth(px: number): number {
  if (!Number.isFinite(px)) return DEFAULT_WIDTH
  return Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(px)))
}

/** The width after `key` on the edge, or null when the key does not resize: ←/→ by 16 px, Home/End to the ends,
 * Enter back to the default. */
export function widthAfterKey(px: number, key: string): number | null {
  switch (key) {
    case 'ArrowLeft':
      return clampWidth(px - STEP)
    case 'ArrowRight':
      return clampWidth(px + STEP)
    case 'Home':
      return MIN_WIDTH
    case 'End':
      return MAX_WIDTH
    case 'Enter':
      return DEFAULT_WIDTH
    default:
      return null
  }
}

export interface SidebarWidth {
  readonly px: Readonly<Ref<number>>
  set(px: number): void
  /** Stores the current width (at a drag's end, after a key). */
  commit(): void
}

export function createSidebarWidth(storage: Storage): SidebarWidth {
  const stored = storage.read('sidebar-width')
  const px = ref(typeof stored === 'number' ? clampWidth(stored) : DEFAULT_WIDTH)
  return {
    px: readonly(px),
    set(value) {
      px.value = clampWidth(value)
    },
    commit() {
      storage.write('sidebar-width', px.value)
    },
  }
}
