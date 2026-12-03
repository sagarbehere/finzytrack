<script setup lang="ts">
// Units of a commodity (a share count, fund units; A-transactions.md Part B, B.1.8; S0222): grouped like their price
// currency when the caller knows it (ADR-0023; BL-0382: no price-currency map yet, so by thousands otherwise), every
// written digit kept, and no colour: a quantity is not a gain or a loss.
import { computed } from 'vue'

import { formatAmount, groupingFor } from '../../domain/format'
import type { Money } from '../../domain/money'

const props = defineProps<{ units: Money; commodity: string; priceCurrency?: string }>()

const text = computed(
  () => `${formatAmount(props.units, groupingFor(props.commodity, props.priceCurrency))} ${props.commodity}`,
)
</script>

<template>
  <span class="whitespace-nowrap tabular-nums">{{ text }}</span>
</template>
