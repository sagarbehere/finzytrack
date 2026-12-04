<script setup lang="ts">
// A per-unit price in its currency (A-transactions.md Part B, B.1.8; S0222): grouped by that currency, every written
// digit kept (a price may carry up to 10 decimals, ADR-0023), and no colour.
import { computed } from 'vue'

import { formatAmount, groupingFor } from '../../domain/format'
import type { Money } from '../../domain/money'

const props = defineProps<{ price: Money; currency: string }>()

const text = computed(() => `${formatAmount(props.price, groupingFor(props.currency))} ${props.currency}`)
</script>

<template>
  <span class="whitespace-nowrap tabular-nums">{{ text }}</span>
</template>
