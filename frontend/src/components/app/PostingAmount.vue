<script setup lang="ts">
// A posting's Amount cell (S1058, A-transactions TS16; Part A "A posting with a cost or a price shows it under its amount
// in Beancount's terms, as written", "One missing amount shows Beancount's computed figure, muted and marked 'auto'";
// board 3: "−10" over "{210.00 USD, 2024-01-03} @@ 2,300.00 USD", "−84.30 auto"). The amount through MoneyText (its
// commodity in the Currency column); an amount Beancount filled in is muted and marked "auto" (a word, read with the
// amount: never colour or hover alone); under it, the cost and price as written (`domain/written.ts`, `writtenOf`),
// smaller, on one line (fix round 1, F6: as board 3 draws it, reaching left over the cell beside it; a number is never
// split from its currency); on a line booked as several rows, only its first row draws them, marked "whole line:"
// (RT1-1). Every text is drawn as text (INV-09).
import { computed } from 'vue'

import type { Money } from '../../domain/money'
import { wholeLineText, type writtenOf } from '../../domain/written'
import MoneyText from './MoneyText.vue'

const props = defineProps<{
  amount: Money
  commodity: string
  auto: boolean
  /** The row's written cost and price (`writtenOf`), or null for none. */
  written: ReturnType<typeof writtenOf>
}>()

const written = computed(() => {
  const w = props.written
  if (w === null) return ''
  return wholeLineText([w.cost, w.price].filter((s) => s !== null).join(' '), w.whole)
})
</script>

<template>
  <span class="flex flex-col items-end">
    <span class="whitespace-nowrap" :class="props.auto ? 'text-muted-foreground italic' : ''">
      <MoneyText :amount="props.amount" :commodity="props.commodity" hide-commodity />
      <template v-if="props.auto"
        >{{ ' '
        }}<span class="bg-chip text-muted-foreground rounded px-1 text-[11px] leading-4 not-italic"
          >auto</span
        ></template
      >
    </span>
    <span v-if="written !== ''" class="text-muted-foreground text-xs whitespace-nowrap tabular-nums">{{
      written
    }}</span>
  </span>
</template>
