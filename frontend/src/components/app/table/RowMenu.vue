<script setup lang="ts">
// The DataTable's ⋯ menu (A-transactions.md Part B, B.1.4 "Row actions"; owner: "Yes to the ⋯ menu."; S0233): one menu
// per table, on the vendored dropdown menu (components/ui/dropdown-menu), opened by the table on its active block (`.`,
// Shift+F10, a right-click, or a press on the block's ⋯) and placed at that block's ⋯ (Reka's `reference`). Its items
// are the page's, each with its key when it has one. It is drawn in the popup layer of its landmark or dialog
// (`popupLayer.ts`, L9.M-6), in place when there is none. It is not modal: a press outside closes it and still reaches
// what it pressed (a row, a button), so focus never ends on the page's body. Opened from a key, its first item takes focus (Reka's
// keyboard entry); from a pointer, the menu itself, and ↓ reaches the first item. Esc or a choice closes it,
// and the table puts focus back on the row's cell (`closed`), never on the ⋯, which is not a Tab stop.
import { DropdownMenuContent, DropdownMenuPortal } from 'reka-ui'
import { computed } from 'vue'

import { DropdownMenu, DropdownMenuItem, DropdownMenuShortcut } from '../../ui/dropdown-menu'
import { chordText } from '../keyGroups'
import { usePopupLayer } from '../popupLayer'
import type { RowMenuItem } from './types'

// the item's type lives in `types.ts` (S0280: a page's .ts code reads it with its types; a type from a .vue file is
// opaque to the type-aware lint there)
export type { RowMenuItem } from './types'

const props = defineProps<{
  items: readonly RowMenuItem[]
  /** The element the menu is placed at: the active block's ⋯. */
  reference: HTMLElement | null
  /** The menu's name: "Actions for Market Hall". */
  label: string
  apple: boolean
}>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ closed: [] }>()

const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)

/** The menu was dismissed by a press outside it: focus stays where that press put it. */
let outside = false
function onCloseFocus(e: Event): void {
  // Reka would focus its trigger; the table has none, so it gives focus back to the row (B.1.5), unless a press outside
  // the menu closed it.
  e.preventDefault()
  if (!outside) emit('closed')
  outside = false
}
</script>

<template>
  <!-- Not modal (S0233 verifier F1, F2): a press on another row reaches that row while the menu closes, and the page
       is never hidden from the accessibility tree around a focusable control -->
  <DropdownMenu v-model:open="open" :modal="false">
    <DropdownMenuPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <!-- Only with its anchor: Reka forwards the props present at the content's first render, so `reference` must be
           there from the start (a later one would never reach the popper). -->
      <DropdownMenuContent
        v-if="props.reference !== null"
        data-slot="dropdown-menu-content"
        :reference="props.reference"
        align="end"
        :side-offset="4"
        :aria-label="props.label"
        class="bg-popover text-popover-foreground z-50 min-w-[12rem] overflow-x-hidden overflow-y-auto rounded-md border p-1 shadow-md"
        @close-auto-focus="onCloseFocus"
        @interact-outside="outside = true"
      >
        <DropdownMenuItem
          v-for="item in props.items"
          :key="item.label"
          :disabled="item.disabled === true"
          @click="item.run()"
        >
          <span v-if="item.note" class="flex flex-col">
            <span>{{ item.label }}</span>
            <span class="text-muted-foreground text-xs">{{ item.note }}</span>
          </span>
          <template v-else>{{ item.label }}</template>
          <DropdownMenuShortcut v-if="item.keys">{{ chordText(item.keys, props.apple) }}</DropdownMenuShortcut>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenuPortal>
  </DropdownMenu>
</template>
