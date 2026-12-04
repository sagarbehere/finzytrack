<script setup lang="ts">
// The totals footer (D7's footer; A-transactions.md Part B, B.1.8; S0226): under the table, outside its scroll container,
// the server's exact totals for the **whole** filter (shared-layer §5 `transactions.totals`), read on their own so they
// never hold the rows back (P10). Board `Main`: "Totals for all 4,213 matching transactions, exact:", one group per
// top-level account type in the server's order with its amounts per currency, "1 unbalanced" at the right; board
// `Compact`: with an account filter, its headline first ("Expenses and sub-accounts, matching postings, whole filter:").
// "Totals · computing…" while the totals load or are of another generation than the rows (`totals.ts`); "Could not read
// the totals." with Try again when the read failed; the rows stay either way. Every number is the server's string,
// drawn by `MoneyText` (the one formatter): no arithmetic here (INV-06, EP-23).
import { computed, ref, useTemplateRef, watch } from 'vue'

import { formatCount } from '../../../domain/format'
import { Button } from '../../ui/button'
import MoneyText from '../MoneyText.vue'
import { footerView, type FooterInput } from './totals'

const props = defineProps<FooterInput & { retrying?: boolean }>()
const emit = defineEmits<{ retry: [] }>()

const view = computed(() => footerView(props))

// Try again goes when the read starts again or answers; focus, if it was on it, goes to the footer itself, never to the
// page's body (INV-33; S0226 verifier F4)
const root = useTemplateRef<HTMLElement>('root')
const refocus = ref(false)
function retry(e?: Event): void {
  refocus.value = e !== undefined && document.activeElement === e.currentTarget
  emit('retry')
}
watch(
  () => (refocus.value ? view.value.kind : null),
  (kind) => {
    if (kind === null || kind === 'failed') return
    refocus.value = false
    if (document.activeElement === null || document.activeElement === document.body) root.value?.focus()
  },
  { flush: 'post' },
)
const countLabel = (n: number) =>
  n === 0
    ? 'No matching transactions.'
    : n === 1
      ? 'Totals for the one matching transaction, exact:'
      : `Totals for all ${formatCount(n)} matching transactions, exact:`
</script>

<template>
  <div
    ref="root"
    role="group"
    tabindex="-1"
    aria-label="Totals for the whole filter"
    class="bg-table-header shadow-card flex flex-wrap items-baseline gap-x-5.5 gap-y-1.5 rounded-xl px-4 py-2.5 text-[13.5px] focus-visible:outline-2"
  >
    <span v-if="view.kind === 'computing'" class="text-muted-foreground">Totals · computing…</span>
    <template v-else-if="view.kind === 'failed'">
      <span class="text-muted-foreground">Could not read the totals.</span>
      <Button variant="outline" size="sm" :disabled="props.retrying === true" @click="retry">Try again</Button>
    </template>
    <template v-else>
      <span v-if="view.headline !== null" class="ft-totals-account">
        <span class="text-muted-foreground">{{ view.headline.label }}</span>
        <template v-for="a in view.headline.amounts" :key="a.commodity">
          {{ ' ' }}<MoneyText class="font-semibold" :amount="a.total" :commodity="a.commodity" signed />
        </template>
      </span>
      <span class="text-muted-foreground ft-totals-count">{{ countLabel(view.transactions) }}</span>
      <span v-for="g in view.roots" :key="g.root" class="ft-totals-root">
        {{ g.root }}
        <template v-for="a in g.amounts" :key="a.commodity">
          {{ ' ' }}<MoneyText class="font-semibold" :amount="a.total" :commodity="a.commodity" signed />
        </template>
      </span>
      <span class="flex-1" />
      <span
        class="ft-totals-unbalanced"
        :class="view.unbalanced > 0 ? 'text-amount-negative font-semibold' : 'text-muted-foreground'"
        >{{ formatCount(view.unbalanced) }} unbalanced</span
      >
    </template>
  </div>
</template>
