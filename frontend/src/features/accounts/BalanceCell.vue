<script setup lang="ts">
// The Balance cell (S0329; A-accounts.md Part A §1 Columns "Balance"; board 1): up to two commodities with their pending
// parts, "+3 more", and the "incl." words of what the figure holds that the rows on screen do not show (MR3-1, MR4-6,
// MR4-25), whose press opens their list ("Counted in Bank but not on its rows": the own postings, each closed account
// with its close date and amount, and "Show closed accounts"). Amounts as stored, no colour (MR14); every amount with
// its code (MR2-3). The words are a button that is no Tab stop (the table's one stop, INV-33), dotted-underlined at
// rest so they read as pressable without a hover (MR2-4): a click or a tap opens the list, and from the keyboard ⌥I
// on the row does (S0329 fix round 1; the `?` list names it); the row's accessible name carries the words (the
// table's `rowName`). Esc, or a choice in the list, gives focus back to the row. Its press is not the row's (it does
// not open Transactions). Nothing appears on hover (MR2-4).
// S0337 (A-accounts UI1b, MR3-23; board 1 "+2 more on Brokerage, opened"): "+3 more" is the breakdown's button, the
// same kind of button as the words: a click, a tap or ⌥E on the row lists every commodity of the balance in its units
// (`BreakdownList.vue`: the account's name, a search, a Commodity and Balance table sortable by either column; parity
// 6.1-6.6), its search field focused; Esc gives focus back to the row. One row popup is open at a time (`view.ts`).
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, inject, onBeforeUnmount, useTemplateRef } from 'vue'

import { ariaKeys } from '../../components/app/keyGroups'
import { KEYS } from '../../components/app/keyActions'
import { usePopupLayer } from '../../components/app/popupLayer'
import { useTablePort } from '../../components/app/table/tablePort'
import { Button } from '../../components/ui/button'
import BreakdownList from './BreakdownList.vue'
import { ACCOUNTS_VIEW, type RowPopup } from './view'
import type { AccountRow } from './tree'

const props = defineProps<{ block: AccountRow; line?: unknown }>()
/** The words are no Tab stop: the table is one (INV-33). */
const OUT_OF_TAB_ORDER = { tabindex: -1 }
const view = inject(ACCOUNTS_VIEW, null)
const port = useTablePort()
const inclKey = ariaKeys(KEYS.accounts.incl, port.apple)
const breakdownKey = ariaKeys(KEYS.accounts.breakdown, port.apple)
const note = computed(() => view?.notes.value.get(props.block.name) ?? null)

/** Whether this row's popup of `kind` is open, as a v-model. */
function popup(kind: RowPopup) {
  return computed({
    get: () => view?.open.value?.kind === kind && view.open.value.name === props.block.name,
    set: (v: boolean) => {
      if (view === null) return
      if (v) view.open.value = { kind, name: props.block.name, byFocus: false }
      else if (view.open.value?.kind === kind && view.open.value.name === props.block.name) view.open.value = null
    },
  })
}
const open = popup('incl')
const breakdown = popup('breakdown')
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const cell = useTemplateRef<HTMLElement>('cell')
const list = useTemplateRef<{ focusSearch(): void }>('list')
/** The breakdown opens with its search field focused (parity 6.1; a press or ⌥E alike). */
function onListOpen(e: Event): void {
  e.preventDefault()
  list.value?.focusSearch()
}
function showClosed(): void {
  open.value = false
  view?.showClosed()
}
/** Closed by Esc or a choice in a list (focus was in it, or already back on its button): focus goes back to the
 * row, not to the words or "+3 more", which are no Tab stop. Closed by a press elsewhere: focus stays where that press
 * put it. */
function onCloseFocus(e: Event, list: string): void {
  const now = document.activeElement
  // opened by its key, the list never took focus: the row still has it, and keeps it (Reka would focus the button)
  if (now !== null && cell.value?.closest('tbody')?.contains(now) === true && !now.closest('.ft-incl, .ft-more')) {
    e.preventDefault()
    return
  }
  if (now !== null && now !== document.body && !now.closest(`${list}, .ft-incl, .ft-more`)) return
  e.preventDefault()
  view?.focusRow(props.block.name)
}
onBeforeUnmount(() => {
  open.value = false
  breakdown.value = false
})
const PILL =
  'text-muted-foreground hover:text-foreground cursor-pointer text-[13px] underline decoration-dotted underline-offset-4 hover:decoration-solid focus-visible:decoration-solid focus-visible:outline-none'
const POPOVER = 'bg-popover text-popover-foreground z-50 rounded-xl border p-3 text-sm shadow-md'
</script>

<template>
  <span ref="cell" class="inline-flex flex-col items-end gap-0.5 text-right">
    <template v-if="props.block.balance !== null">
      <span class="inline-flex flex-wrap items-baseline justify-end gap-x-2.5">
        <span v-for="f in props.block.balance.shown" :key="f.commodity" class="whitespace-nowrap tabular-nums"
          >{{ f.text
          }}<span v-if="f.pending !== null" class="text-muted-foreground text-[13px]"> · {{ f.pending }}</span></span
        >
        <PopoverRoot v-if="props.block.balance.more !== null" v-model:open="breakdown">
          <PopoverTrigger
            v-bind="OUT_OF_TAB_ORDER"
            :aria-keyshortcuts="breakdownKey"
            :aria-label="`${props.block.balance.more}: every commodity of ${props.block.name}`"
            :class="['ft-more whitespace-nowrap', PILL]"
            @click.stop
            >{{ props.block.balance.more }}</PopoverTrigger
          >
          <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
            <PopoverContent
              align="end"
              :side-offset="4"
              :class="['ft-more-list w-80', POPOVER]"
              @open-auto-focus="onListOpen"
              @close-auto-focus="(e: Event) => onCloseFocus(e, '.ft-more-list')"
            >
              <BreakdownList ref="list" :name="props.block.name" :all="props.block.balance.all" />
            </PopoverContent>
          </PopoverPortal>
        </PopoverRoot>
      </span>
      <PopoverRoot v-if="note !== null" v-model:open="open">
        <PopoverTrigger v-bind="OUT_OF_TAB_ORDER" :aria-keyshortcuts="inclKey" :class="['ft-incl', PILL]" @click.stop>{{
          note.words
        }}</PopoverTrigger>
        <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
          <PopoverContent
            align="end"
            :side-offset="4"
            :class="['ft-incl-list w-80', POPOVER]"
            @close-auto-focus="(e: Event) => onCloseFocus(e, '.ft-incl-list')"
          >
            <p class="mb-2 font-semibold">Counted in {{ props.block.segment }} but not on its rows</p>
            <ul class="flex flex-col gap-1">
              <li v-for="l in note.lines" :key="l.label" class="flex items-baseline justify-between gap-3">
                <span class="min-w-0 break-words"
                  >{{ l.label
                  }}<span v-if="l.closed !== null" class="text-muted-foreground"> · {{ l.closed }}</span></span
                >
                <span class="whitespace-nowrap tabular-nums">{{ l.amount }}</span>
              </li>
            </ul>
            <Button v-if="note.closed" variant="link" size="sm" class="mt-2 h-auto p-0" @click="showClosed"
              >Show closed accounts</Button
            >
          </PopoverContent>
        </PopoverPortal>
      </PopoverRoot>
    </template>
  </span>
</template>
