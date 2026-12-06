<script setup lang="ts">
// A figure that drills into Transactions (S0227; A-transactions.md Part B, B.1.7; visual-language §7 "Balances are
// links to their transactions"): `<a href tabindex="0">` (WebKit leaves links out of the Tab order otherwise) with the
// neutral balance-link look, its href the Transactions URL of `filters` with the "From:" label, its `id` the figure's
// element id that Back returns focus to (stable by construction: `drill-<widget id>-<row key>`, the page's job).
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import type { TxnFilters } from '../../../domain/transactionFilters'
import { useDrillLink } from './useDrillLink'

const props = defineProps<{ id: string; filters: Partial<TxnFilters>; from: string }>()
const drill = useDrillLink()
const router = useRouter()
const to = computed(() => drill.to(props.filters, props.from))
const href = computed(() => router.resolve(to.value).href)
</script>

<template>
  <a
    :id="props.id"
    :href="href"
    tabindex="0"
    class="decoration-link-underline hover:text-primary underline decoration-dotted underline-offset-4 hover:decoration-current hover:decoration-solid focus-visible:outline-2"
    @click="drill.open($event, props.id, to)"
    ><slot
  /></a>
</template>
