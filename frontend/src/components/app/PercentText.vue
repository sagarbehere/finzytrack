<script setup lang="ts">
// A percent the server computed (A-transactions.md Part B, B.1.8; S0222), sent as a decimal already in percent units
// (`12.5` is 12.5%): the frontend multiplies nothing (INV-06). Grouped by thousands, the real minus sign, no colour.
// A percent reuses the plain-decimal `Money` grammar and brand for now; it gets its own brand when the first server
// percent field arrives (S0222 verifier F4).
import { computed } from 'vue'

import { formatAmount } from '../../domain/format'
import type { Money } from '../../domain/money'

const props = defineProps<{ value: Money }>()

const text = computed(() => `${formatAmount(props.value, 'thousands')}%`)
</script>

<template>
  <span class="whitespace-nowrap tabular-nums">{{ text }}</span>
</template>
