<script setup lang="ts">
// A table cell's amounts (visual-language §7; A-transactions.md Part B, B.1.8; S0222): right-aligned, tabular figures,
// never wrapping, one line per currency, each a MoneyText (in the text colour, the sign in the text: S1046, R2-D42). The cell itself (`td`) and any
// link around an amount are the table's.
import type { Money } from '../../domain/money'
import MoneyText from './MoneyText.vue'

const props = defineProps<{
  amounts: readonly { amount: Money; commodity: string }[]
  signed?: boolean
  hideCommodity?: boolean
}>()
</script>

<template>
  <span class="block text-right whitespace-nowrap tabular-nums">
    <MoneyText
      v-for="(line, index) in props.amounts"
      :key="index"
      class="block"
      :amount="line.amount"
      :commodity="line.commodity"
      :signed="props.signed"
      :hide-commodity="props.hideCommodity"
    />
  </span>
</template>
