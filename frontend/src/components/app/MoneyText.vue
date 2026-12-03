<script setup lang="ts">
// An amount and its commodity (shared-layer §6 "Number family (D4)"; A-transactions.md Part B, B.1.8; S0222), written
// by the one formatter (`domain/format.ts`): grouped by its currency, every digit as the server sent it. Green when
// positive and red when negative, v0.3's colours (owner, "Keep v0.3 colours"); the sign is in the text too (the real
// minus `−`; WCAG 1.4.1), and a value whose digits are all zero has neither sign nor colour. `signed` adds `+` to a
// positive value (the footer's totals); `hide-commodity` leaves the commodity to its own column (the grid's amount
// cell), still grouping by it. The commodity is drawn as text (INV-09).
import { computed } from 'vue'

import { formatAmount, groupingFor } from '../../domain/format'
import { signOf, type Money } from '../../domain/money'

const props = defineProps<{ amount: Money; commodity: string; signed?: boolean; hideCommodity?: boolean }>()

const text = computed(() => {
  const number = formatAmount(props.amount, groupingFor(props.commodity), { signed: props.signed })
  return props.hideCommodity ? number : `${number} ${props.commodity}`
})
const tone = computed(() => {
  const sign = signOf(props.amount)
  return sign > 0 ? 'text-amount-positive' : sign < 0 ? 'text-amount-negative' : ''
})
</script>

<template>
  <span class="whitespace-nowrap tabular-nums" :class="tone">{{ text }}</span>
</template>
