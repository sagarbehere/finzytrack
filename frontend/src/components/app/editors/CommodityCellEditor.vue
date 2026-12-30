<script setup lang="ts">
// The Currency cell's editor (S1055, A-transactions TS15; Part A "Currency: a list of existing commodities only"; B.2.3
// `commodity`; board 3's B): the cell picker (`CellCombobox`) over the commodities catalog (`catalog/commodities.ts`,
// `commodities.list`): the ledger's codes exactly as written, filtered as you type (contains, case ignored, NFC:
// `cellChoice.matches`); never a new code. The footer: "Existing commodities only · type to search" (board 3).
import { computed } from 'vue'

import { useCommodities } from '../../../catalog/commodities'
import { matches, type PickOption } from '../table/cellChoice'
import type { EditorExit } from '../table/gridKeys'
import CellCombobox from './CellCombobox.vue'

const props = defineProps<{
  ws: string
  start: string
  selectAll: boolean
  label: string
  held: string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const commodities = useCommodities(() => props.ws)
const status = computed(() => (commodities.isError.value ? 'error' : commodities.isPending.value ? 'loading' : 'ready'))
function choices(filter: string): readonly PickOption[] {
  return (commodities.data.value ?? []).filter((c) => matches(c, filter)).map((name) => ({ name }))
}
</script>

<template>
  <CellCombobox
    :start="props.start"
    :select-all="props.selectAll"
    :label="props.label"
    :held="props.held"
    :choices="choices"
    :status="status"
    list-label="Commodities"
    loading-text="Loading commodities…"
    error-text="Could not read the commodities."
    :retry="() => void commodities.refetch()"
    :no-match="(text: string) => `No commodity matches “${text}”.`"
    none-text="There are no commodities to choose."
    :footer="() => 'Existing commodities only · type to search'"
    :done="props.done"
  />
</template>
