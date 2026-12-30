// The DataTable's selection (B.1.5; the rules pure in `selection.ts`), split from `DataTable.vue` by S1049 (BL-1046),
// unchanged:
// - **By block, bound to the read it was made in** (`readKey`; technical review T2): a new read key clears it and a
//   polite status line says "Selection cleared: the filter changed."
// - The header checkbox's state (v0.3's 5.2; S0233).
// - **S1045:** "Select all N matching" (the whole read, bound to its read key), Clear, and `keepLoaded(ids)` (fix round
//   1, V1): after the ledger changed and the held pages were read again, selected blocks no longer among them are let
//   go, with "Selection updated: the ledger changed." (or "cleared"). S1066: a block a save rewrote follows its new id
//   by the page's `remapFocus` (the server's pairs only), an exclusion of "all matching" too, said nothing when none
//   was let go.
// Every change is emitted (`selectionChange`) and empties the status line.
import { computed, ref, shallowRef, watch, type ComputedRef, type Ref, type ShallowRef } from 'vue'

import type { TableProps } from './props'
import {
  clear,
  emptySelection,
  headerState,
  isSelected,
  keepLoaded,
  rebind,
  selectAllMatching,
  type Selection,
} from './selection'

export interface TableSelection {
  readonly selection: Readonly<ShallowRef<Selection>>
  /** The polite status line ("Selection cleared: the filter changed."). */
  readonly status: Ref<string>
  readonly setSelection: (next: Selection) => void
  /** The header checkbox: all, some or none of the loaded blocks selected. */
  readonly header: ComputedRef<'all' | 'some' | 'none'>
  readonly selectedOf: (id: string) => boolean
  readonly selectAll: () => void
  readonly clearSelection: () => void
  readonly keepLoaded: (loaded: readonly string[]) => void
}

export function useTableSelection<B, L>(
  props: TableProps<B, L>,
  order: ComputedRef<string[]>,
  emit: (selection: Selection) => void,
): TableSelection {
  const selection = shallowRef<Selection>(emptySelection(props.readKey))
  const status = ref('')
  function setSelection(next: Selection): void {
    selection.value = next
    status.value = ''
    emit(next)
  }
  watch(
    () => props.readKey,
    (key) => {
      const { selection: next, cleared } = rebind(selection.value, key)
      if (next === selection.value) return
      setSelection(next)
      if (cleared) status.value = 'Selection cleared: the filter changed.'
    },
  )
  const header = computed(() => headerState(selection.value, order.value))
  const selectedOf = (id: string) => props.selectable && isSelected(selection.value, id)
  return {
    selection,
    status,
    setSelection,
    header,
    selectedOf,
    selectAll() {
      if (props.selectable) setSelection(selectAllMatching(props.readKey))
    },
    clearSelection() {
      setSelection(clear(selection.value))
    },
    keepLoaded(loaded) {
      const { selection: next, dropped } = keepLoaded(selection.value, loaded, props.remapFocus)
      if (next === selection.value) return
      // S1066 round 2 (V2-2): rows a save rewrote follow their new ids even when none was dropped (said nothing then)
      setSelection(next)
      if (dropped === 0) return
      const empty = !next.all && next.ids.size === 0
      status.value = empty ? 'Selection cleared: the ledger changed.' : 'Selection updated: the ledger changed.'
    },
  }
}
