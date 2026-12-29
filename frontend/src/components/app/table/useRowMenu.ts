// The row's ⋯ menu (S0233; `RowMenu`), split from `DataTable.vue` by S1049 (BL-1046), unchanged: Shift+F10, a
// right-click or the ⋯ drawn over the active, focused or hovered row's right edge opens it on that row, which becomes
// the active one; focus goes back to the row's cell when it closes by Esc or a choice (B.1.5), the neighbour's when its
// block left the data while it was open (S0224). Without the page's `rowMenu` nothing opens.
import { computed, nextTick, shallowRef, type ComputedRef, type ShallowRef } from 'vue'

import type { TableProps } from './props'
import type { RowMenuItem, TableBlock } from './types'
import type { TableBlocks } from './useTableBlocks'
import type { TableCursor } from './useTableCursor'
import type { TableFocus } from './useTableFocus'

export interface RowMenuState<B, L> {
  /** The ⋯ the menu is anchored at. */
  readonly menuAt: Readonly<ShallowRef<HTMLElement | null>>
  /** A row's name for its ⋯ and menu: the page's `rowLabel`, else "this row". */
  readonly labelOf: (block: B) => string
  readonly menuEntry: ComputedRef<TableBlock<B, L> | undefined>
  readonly menuItems: ComputedRef<readonly RowMenuItem[]>
  /** Opens the menu on block `id`, which becomes the active block, at its ⋯. */
  readonly openMenu: (id: string) => Promise<void>
  /** A press on a block's ⋯ (a stable function: every block takes it as a prop, P3). */
  readonly pressMenu: (id: string) => void
  /** The menu closed by Esc or a choice. */
  readonly menuClosed: () => void
}

export function useRowMenu<B, L>(
  props: TableProps<B, L>,
  cursor: TableCursor<B, L>,
  blocks: TableBlocks<B, L>,
  focus: TableFocus,
): RowMenuState<B, L> {
  const { activeId, menuOpen, menuFor } = cursor
  const menuAt = shallowRef<HTMLElement | null>(null)
  const labelOf = (block: B) => props.rowLabel?.(block) ?? 'this row'
  const menuEntry = computed(() => {
    const i = menuFor.value === null ? undefined : blocks.indexById.value.get(menuFor.value)
    return i === undefined ? undefined : props.blocks[i]
  })
  const menuItems = computed((): readonly RowMenuItem[] =>
    menuEntry.value === undefined ? [] : (props.rowMenu?.(menuEntry.value.block) ?? []),
  )
  async function openMenu(id: string): Promise<void> {
    if (props.rowMenu === null) return
    activeId.value = id
    const button = () =>
      document.getElementById(blocks.domId(id))?.querySelector<HTMLElement>('.ft-row-actions button') ?? null
    // The ⋯ of a drawn block is in the document already: the menu opens in this task, so a key pressed right after
    // Shift+F10 reaches the menu, not the row. Else (not yet drawn) after the next render.
    if (button() === null) await nextTick()
    menuAt.value = button()
    menuFor.value = id
    menuOpen.value = true
  }
  function pressMenu(id: string): void {
    void openMenu(id)
  }
  function menuClosed(): void {
    const id = activeId.value
    if (id !== null) void focus.focusSoon(id)
  }
  return { menuAt, labelOf, menuEntry, menuItems, openMenu, pressMenu, menuClosed }
}
