<script setup lang="ts">
// The balance breakdown's list (S0337, A-accounts UI1b; parity 6.1-6.6, S.7, MR3-23; board 1 "+2 more on Brokerage,
// opened"; CAP-ACCT-BREAKDOWN), drawn in "+3 more"'s popover: the account's name, a search field ("Find a
// commodity"), and a table of every commodity with its balance in units (no code: the Commodity column says it), in
// the cell's order (operating currencies first, then by code); a press on a column's header sorts by it (again: the
// other way, a third time: the cell's order), `aria-sort` saying which; "No commodity matches." when the search finds
// none. Amounts as stored, no colour (MR14). The order and the search are `breakdown.ts`'s.
import { computed, ref } from 'vue'

import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { breakdownLines, nextBreakdownSort, type BreakdownSort } from './breakdown'
import type { FigureWords } from './tree'

const props = defineProps<{ name: string; all: readonly FigureWords[] }>()
const text = ref('')
const sort = ref<BreakdownSort>(null)
const lines = computed(() => breakdownLines(props.all, text.value, sort.value))
const ariaSort = (by: 'commodity' | 'balance') =>
  sort.value?.by !== by ? 'none' : sort.value.up ? 'ascending' : 'descending'
const arrow = (by: 'commodity' | 'balance') => (sort.value?.by !== by ? '' : sort.value.up ? ' ↑' : ' ↓')
function press(by: 'commodity' | 'balance'): void {
  sort.value = nextBreakdownSort(sort.value, by)
}
const field = ref<{ $el?: HTMLElement } | null>(null)
/** The search field takes focus when the list opens (the popover's open-auto-focus). */
function focusSearch(): void {
  const el = field.value?.$el
  ;(el instanceof HTMLInputElement ? el : el?.querySelector('input'))?.focus()
}
defineExpose({ focusSearch })
</script>

<template>
  <div>
    <p class="mb-2 font-semibold break-words">{{ props.name }}</p>
    <Input
      ref="field"
      :model-value="text"
      class="ft-more-search mb-2 h-8"
      placeholder="Find a commodity"
      aria-label="Find a commodity"
      @update:model-value="text = String($event)"
    />
    <table class="w-full">
      <thead>
        <tr class="text-muted-foreground text-xs">
          <th scope="col" class="pb-1 text-left font-normal" :aria-sort="ariaSort('commodity')">
            <Button variant="ghost" size="sm" class="h-auto px-0 py-0.5 text-xs font-normal" @click="press('commodity')"
              >Commodity{{ arrow('commodity') }}</Button
            >
          </th>
          <th scope="col" class="pb-1 text-right font-normal" :aria-sort="ariaSort('balance')">
            <Button variant="ghost" size="sm" class="h-auto px-0 py-0.5 text-xs font-normal" @click="press('balance')"
              >Balance{{ arrow('balance') }}</Button
            >
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="f in lines" :key="f.commodity" class="border-t">
          <td class="py-1 pr-3 break-all">{{ f.commodity }}</td>
          <td class="py-1 text-right whitespace-nowrap tabular-nums">{{ f.units }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="lines.length === 0" class="text-muted-foreground py-2 text-center">No commodity matches.</p>
  </div>
</template>
