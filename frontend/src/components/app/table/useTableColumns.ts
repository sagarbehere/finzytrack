// The DataTable's columns (S0225; B.1.4): the page's columns with the table's own checkbox column first when blocks can be
// selected, the live settings (`useTableSettings`, kept per table and per workspace through the port), the column model
// over them (`useColumnModel`), the density, the columns ⌘C copies, and the ⋯'s column. Split from `DataTable.vue` by
// S1049 (BL-1046), unchanged.
import { computed, type ComputedRef } from 'vue'

import type { TableProps } from './props'
import { SELECT_COLUMN } from './probe'
import type { TablePort } from './tablePort'
import type { Density } from './tableSettings'
import type { TableColumn } from './types'
import { useColumnModel, type ColumnModel } from './useColumnModel'
import { useTableSettings, type LiveTableSettings } from './useTableSettings'

export interface TableColumns<B, L> {
  readonly live: LiveTableSettings
  readonly model: ColumnModel<B, L>
  readonly density: ComputedRef<Density>
  /** The visible page columns, in order, for ⌘C (never the checkbox column). */
  readonly copyColumns: ComputedRef<readonly TableColumn<B, L>[]>
  /** The ⋯ column (zero wide, after the others) is drawn when the page gives a row menu. */
  readonly hasMenu: ComputedRef<boolean>
  /** The ⋯'s own column: 40 px with `menuRoom` (the button, 28 px, and its 6 px inset each side), else none. */
  readonly menuWidth: ComputedRef<number>
  /** A tree's indentation step per level: 24 px, 16 px in the compact density (A-accounts.md MR9). */
  readonly treeStep: ComputedRef<number>
}

export function useTableColumns<B, L>(props: TableProps<B, L>, port: TablePort): TableColumns<B, L> {
  const select: TableColumn<B, L> = {
    id: SELECT_COLUMN,
    header: 'Selected',
    scope: 'block',
    kind: 'text',
    width: { initial: 44, min: 44 },
    pinned: true,
    cell: { render: () => null },
    copyText: () => '',
  }
  const allColumns = computed(() => (props.selectable ? [select, ...props.columns] : props.columns))
  const live = useTableSettings(props.tableId, props.label, () => props.columns, port.settings?.() ?? null)
  const model = useColumnModel(
    () => allColumns.value,
    () => live.settings.value,
  )
  const density = computed((): Density => (props.densityToggle ? live.settings.value.density : 'comfortable'))
  const copyColumns = computed(() => model.layout.value.map((c) => c.column).filter((c) => c.id !== SELECT_COLUMN))
  const hasMenu = computed(() => props.rowMenu !== null)
  const menuWidth = computed(() => (hasMenu.value && props.menuRoom ? 40 : 0))
  const treeStep = computed(() => (density.value === 'compact' ? 16 : 24))
  return { live, model, density, copyColumns, hasMenu, menuWidth, treeStep }
}
