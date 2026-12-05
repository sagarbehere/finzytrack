<script setup lang="ts" generic="Vs extends AccountValues">
// The filter bar's account field (S0241, BL-0420; A-transactions.md Part A "Filter bar", Part B B.1.6, B.1.9; board
// `Main`: "Any account ▾"): an AccountCombobox for a filter (`use="filter"`) over the workspace's declared accounts and,
// since S0245, their parents ("Expenses (and sub-accounts)", board `Compact`). A pick sets the `account` filter
// to that account and its sub-accounts (`{name, match: 'subtree'}`) through `useFilters`, so the URL and the read
// follow after the bar's pause, and the chip "Account: Expenses (and sub-accounts)" (boards `Compact`, `Account`)
// takes the field's place: the field is shown only while no account is filtered (one control per filter), and focus
// goes to the new chip's ×. The chip's × removes the filter and the field comes back. An exact match comes only from a
// link (`accountMatch=exact`). A page puts it in FilterBar's `account` slot.
import { computed, nextTick } from 'vue'

import AccountCombobox from '../accounts/AccountCombobox.vue'
import type { AccountValues } from './types'
import type { UseFilters } from './useFilters'

const props = defineProps<{
  filters: UseFilters<Vs>
  /** The workspace whose accounts are offered. */
  ws: string
  /** FilterBar's slot scope: puts focus on a chip's ×. */
  focusChip: (id: string) => void
}>()

const held = computed(() => props.filters.values.value.account)

function onPick(name: string): void {
  // (the cast is the generic's, as in FilterBar: vue-tsc needs it, while the lint reads `Vs` as unconstrained)
  // eslint-disable-next-line @typescript-eslint/no-unnecessary-type-assertion -- vue-tsc needs it (see above)
  props.filters.set({ account: { name, match: 'subtree' } } as Partial<Vs>)
  // the field leaves as the chip arrives; focus goes to the chip's × once both are drawn
  void nextTick(() => {
    props.focusChip('account')
  })
}
</script>

<template>
  <AccountCombobox
    v-if="held === undefined"
    :ws="props.ws"
    :model-value="null"
    label="Filter by account"
    placeholder="Any account"
    use="filter"
    @update:model-value="onPick"
  />
</template>
