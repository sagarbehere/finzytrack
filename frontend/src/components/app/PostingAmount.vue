<script setup lang="ts">
// A posting's Amount cell (S1058, A-transactions TS16; Part A "A posting with a cost or a price shows it under its amount
// in Beancount's terms, as written", "One missing amount shows Beancount's computed figure, muted and marked 'auto'";
// board 3: "−10" over "{210.00 USD, 2024-01-03} @@ 2,300.00 USD", "−84.30 auto"). The amount through MoneyText (its
// commodity in the Currency column); an amount Beancount filled in is muted and marked "auto" (a word, read with the
// amount: never colour or hover alone); under it, the cost and price as written (`domain/written.ts`), smaller. Every
// text is drawn as text (INV-09).
import { computed } from 'vue'

import type { Money } from '../../domain/money'
import { costText, priceText, type WrittenCost, type WrittenPrice } from '../../domain/written'
import MoneyText from './MoneyText.vue'

const props = defineProps<{
  amount: Money
  commodity: string
  auto: boolean
  cost: WrittenCost | null
  price: WrittenPrice | null
}>()

const written = computed(() =>
  [props.cost === null ? null : costText(props.cost), props.price === null ? null : priceText(props.price)]
    .filter((s) => s !== null)
    .join(' '),
)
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
    <span v-if="written !== ''" class="text-muted-foreground text-xs tabular-nums">{{ written }}</span>
  </span>
</template>
