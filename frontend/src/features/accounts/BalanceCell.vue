<script setup lang="ts">
// The Balance cell (S0329; A-accounts.md Part A §1 Columns "Balance"; board 1): up to two commodities with their pending
// parts, "+3 more", and the "incl." words of what the figure holds that the drawn rows do not show (MR3-1, MR4-6,
// MR4-25), whose press opens their list ("Counted in Bank but not on its rows": the own postings, each closed account
// with its close date and amount, and "Show closed accounts"). Amounts as stored, no colour (MR14); every amount with
// its code (MR2-3). The words are a button that is no Tab stop (the table's one stop, INV-33): a click or a tap opens
// the list; the keyboard reaches the same facts in the row's name, the toggle "Show closed accounts" (the accounts as
// rows) and the details panel (⌥O, UI1c, MR2-7). Its press is not the row's (it does not open Transactions).
// Nothing appears on hover (MR2-4).
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, inject, ref } from 'vue'

import { usePopupLayer } from '../../components/app/popupLayer'
import { Button } from '../../components/ui/button'
import { ACCOUNTS_VIEW } from './view'
import type { AccountRow } from './tree'

const props = defineProps<{ block: AccountRow; line?: unknown }>()
/** The words are no Tab stop: the table is one (INV-33). */
const OUT_OF_TAB_ORDER = { tabindex: -1 }
const view = inject(ACCOUNTS_VIEW, null)
const note = computed(() => view?.notes.value.get(props.block.name) ?? null)
const open = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
function showClosed(): void {
  open.value = false
  view?.showClosed()
}
</script>

<template>
  <span class="inline-flex flex-col items-end gap-0.5 text-right">
    <template v-if="props.block.balance !== null">
      <span class="inline-flex flex-wrap items-baseline justify-end gap-x-2.5">
        <span v-for="f in props.block.balance.shown" :key="f.commodity" class="whitespace-nowrap tabular-nums"
          >{{ f.text
          }}<span v-if="f.pending !== null" class="text-muted-foreground text-[13px]"> · {{ f.pending }}</span></span
        >
        <span v-if="props.block.balance.more !== null" class="text-muted-foreground text-[13px] whitespace-nowrap">{{
          props.block.balance.more
        }}</span>
      </span>
      <PopoverRoot v-if="note !== null" v-model:open="open">
        <PopoverTrigger
          v-bind="OUT_OF_TAB_ORDER"
          class="ft-incl text-muted-foreground hover:text-foreground cursor-pointer text-[13px] underline-offset-4 hover:underline focus-visible:underline focus-visible:outline-none"
          @click.stop
          >{{ note.words }}</PopoverTrigger
        >
        <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
          <PopoverContent
            align="end"
            :side-offset="4"
            class="bg-popover text-popover-foreground z-50 w-80 rounded-xl border p-3 text-sm shadow-md"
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
