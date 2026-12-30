<script setup lang="ts">
// An amount and its commodity (shared-layer §6 "Number family (D4)"; A-transactions.md Part B, B.1.8; S0222), written
// by the one formatter (`domain/format.ts`): grouped by its currency, every digit as the server sent it. **In the text
// colour on every page** (S1046; A-transactions R2-D42, owner: "(b) Neutral amounts (Recommended)"; J-D8, owner: "One
// scale (Recommended)"; conventions §2: no colour on an amount or a balance by itself; it replaces v0.3's green and
// red): the sign is in the text (the real minus `−`), and a value whose digits are all zero has no sign. Red is for
// what fails or blocks, drawn by the words that say so, never by an amount's sign. `signed` adds `+` to a positive
// value (a change or a difference, conventions §3: never a posting, a balance or a total); `hide-commodity` leaves the
// commodity to its own column (the grid's amount cell), still grouping by it. The commodity is drawn as text (INV-09).
import { computed } from 'vue'

import { formatAmount, groupingFor } from '../../domain/format'
import type { Money } from '../../domain/money'

const props = defineProps<{ amount: Money; commodity: string; signed?: boolean; hideCommodity?: boolean }>()

const text = computed(() => {
  const number = formatAmount(props.amount, groupingFor(props.commodity), { signed: props.signed })
  return props.hideCommodity ? number : `${number} ${props.commodity}`
})
</script>

<template>
  <span class="whitespace-nowrap tabular-nums">{{ text }}</span>
</template>
