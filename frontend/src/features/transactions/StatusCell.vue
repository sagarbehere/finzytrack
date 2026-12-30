<script setup lang="ts">
// The Status cell (S1046, A-transactions TS12; Part A "Layout and columns": "Status column, problems first"; boards 1
// and 9; `status.ts` decides the kinds and the words). Each status is an icon whose accessible name is its words
// (INV-18: never colour alone; never emoji): a red warning triangle for "Unbalanced" (J-D8: red for what fails), `!`
// for pending, a paperclip with the count for documents. **Nothing only on hover** (R2-D26, EP-31): the words show in
// a tooltip while the row has focus (board 9's "focus on the status icon"), as well as on hover; on an unbalanced row
// it adds ⌥U's words ("⌥U next unbalanced"). The tooltip is drawn in the popup layer (never clipped by the table's
// scroll region or a pinned cell below) and is the same words the icons already say to a screen reader, so it is
// hidden from one (`aria-hidden` on its body).
import { CircleDot, Paperclip, Trash2, TriangleAlert } from '@lucide/vue'
import { TooltipArrow, TooltipContent, TooltipPortal } from 'reka-ui'
import { computed, ref } from 'vue'

import { KEYS } from '../../components/app/keyActions'
import { keysText } from '../../components/app/keyGroups'
import { usePopupLayer } from '../../components/app/popupLayer'
import { useTablePort } from '../../components/app/table/tablePort'
import { Kbd } from '../../components/ui/kbd'
import { Tooltip, TooltipTrigger } from '../../components/ui/tooltip'
import type { TxnLine, TxnRow } from './columns'
import { rowMarks } from './status'

const props = defineProps<{ block: TxnRow; line: TxnLine | undefined; focused: boolean }>()

const marks = computed(() => rowMarks(props.block))
const unbalanced = computed(() => marks.value.some((m) => m.kind === 'unbalanced'))
const port = useTablePort()
const nextKey = keysText(KEYS.transactions.next_unbalanced, port.apple)
// a pointer over the icons opens it too (Reka tells); focus on the row keeps it open
const hovered = ref(false)
const open = computed(() => props.focused || hovered.value)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
</script>

<template>
  <Tooltip v-if="marks.length > 0" :open="open" :delay-duration="300" @update:open="(v: boolean) => (hovered = v)">
    <TooltipTrigger as-child>
      <span class="ft-status inline-flex h-[1lh] items-center gap-1 align-top">
        <template v-for="m in marks" :key="m.kind">
          <span v-if="m.kind === 'unbalanced'" role="img" :aria-label="m.words" class="text-destructive inline-flex"
            ><TriangleAlert aria-hidden="true" class="size-3.75"
          /></span>
          <span v-else-if="m.kind === 'pending'" role="img" :aria-label="m.words" class="font-bold">!</span>
          <!-- S1067: the draft's kinds (a dot for a changed row, as board 4 draws it; a bin for a deleted one) -->
          <span v-else-if="m.kind === 'changed'" role="img" :aria-label="m.words" class="text-primary inline-flex"
            ><CircleDot aria-hidden="true" class="size-3.75"
          /></span>
          <span v-else-if="m.kind === 'deleted'" role="img" :aria-label="m.words" class="text-destructive inline-flex"
            ><Trash2 aria-hidden="true" class="size-3.75"
          /></span>
          <template v-else>
            <span role="img" :aria-label="m.words" class="inline-flex"
              ><Paperclip aria-hidden="true" class="size-3.75"
            /></span>
            <span aria-hidden="true" class="text-xs">{{ m.count }}</span>
          </template>
        </template>
      </span>
    </TooltipTrigger>
    <TooltipPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <TooltipContent
        side="bottom"
        align="start"
        :side-offset="4"
        class="bg-foreground text-background z-50 max-w-90 rounded-md px-3 py-1.5 text-xs text-balance"
      >
        <div data-slot="ft-status-words" aria-hidden="true">
          <p v-for="m in marks" :key="m.kind">{{ m.words }}</p>
          <p v-if="unbalanced" class="mt-1">
            <Kbd class="mr-1">{{ nextKey }}</Kbd> next unbalanced
          </p>
        </div>
        <TooltipArrow class="fill-foreground" />
      </TooltipContent>
    </TooltipPortal>
  </Tooltip>
</template>
