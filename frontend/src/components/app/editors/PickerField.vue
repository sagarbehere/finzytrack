<script setup lang="ts">
// A commodity field of a form (S1058, A-transactions TS16; board 3's C: "Commodity VTI ▾", "Currency USD ▾"): closed, a
// button with the chosen code and ▾; Enter, Space, a press or a typed character opens the cell picker in its place
// (`CellCombobox`, the Currency cell's: the ledger's commodities, filtered as you type, INV-15: never a typed code). The
// picker's exits act on the form: Enter and a press on an option keep the pick (focus back on the field); Tab and
// Shift+Tab keep it and go on to the next or previous field; Esc and leaving any other way keep the value the field
// had. It only asks: the form keeps the value (`change`).
import { ChevronDown } from '@lucide/vue'
import { computed, nextTick, ref, useTemplateRef } from 'vue'

import { useCommodities } from '../../../catalog/commodities'
import { pressFacts, typedCharacter } from '../keyGroups'
import { matches, type PickOption } from '../table/cellChoice'
import type { EditorExit } from '../table/gridKeys'
import CellCombobox from './CellCombobox.vue'

const props = defineProps<{
  ws: string
  /** The field's name ("Commodity", "Cost currency"). */
  label: string
  /** The chosen code, or null for none. */
  value: string | null
  id: string
}>()
const emit = defineEmits<{
  change: [value: string]
  /** Tab or Shift+Tab kept the pick: the form moves focus on from this field. */
  move: [direction: 'next' | 'previous', from: HTMLElement]
}>()

const commodities = useCommodities(() => props.ws)
const status = computed(() => (commodities.isError.value ? 'error' : commodities.isPending.value ? 'loading' : 'ready'))
function choices(filter: string): readonly PickOption[] {
  return (commodities.data.value ?? []).filter((c) => matches(c, filter)).map((name) => ({ name }))
}

const button = useTemplateRef<HTMLButtonElement>('button')
const open = ref(false)
const start = ref('')
const selectAll = ref(true)

function openWith(text: string | null): void {
  start.value = text ?? props.value ?? ''
  selectAll.value = text === null
  open.value = true
}
function onKeydown(e: KeyboardEvent): void {
  const typed = typedCharacter(pressFacts(e))
  if (typed === null) return
  e.preventDefault()
  openWith(typed)
}
function done(how: EditorExit | 'blur', value: string): void {
  open.value = false
  if (how !== 'cancel' && how !== 'blur' && value !== '' && value !== props.value) emit('change', value)
  void nextTick(() => {
    const el = button.value
    if (el === null) return
    if (how === 'right' || how === 'left') emit('move', how === 'right' ? 'next' : 'previous', el)
    else if (how !== 'blur') el.focus()
  })
}
</script>

<template>
  <span v-if="open" class="block px-2 py-1">
    <CellCombobox
      :start="start"
      :select-all="selectAll"
      :label="props.label"
      :held="props.value ?? ''"
      :choices="choices"
      :status="status"
      list-label="Commodities"
      loading-text="Loading commodities…"
      error-text="Could not read the commodities."
      :retry="() => void commodities.refetch()"
      :no-match="(text: string) => `No commodity matches “${text}”.`"
      none-text="There are no commodities to choose."
      :footer="() => 'Existing commodities only · type to search'"
      :done="done"
    />
  </span>
  <button
    v-else
    :id="props.id"
    ref="button"
    type="button"
    aria-haspopup="listbox"
    :aria-label="`${props.label}: ${props.value ?? 'none'}`"
    class="border-input bg-card focus-visible:border-ring focus-visible:ring-ring/50 flex h-9 w-full min-w-0 items-center rounded-md border px-3 text-left text-sm shadow-xs outline-none focus-visible:ring-3"
    @click="openWith(null)"
    @keydown="onKeydown"
  >
    <span class="min-w-0 flex-1 truncate" :class="props.value === null ? 'text-muted-foreground' : ''">{{
      props.value ?? 'None'
    }}</span>
    <ChevronDown aria-hidden="true" class="size-3.5 shrink-0 opacity-60" />
  </button>
</template>
