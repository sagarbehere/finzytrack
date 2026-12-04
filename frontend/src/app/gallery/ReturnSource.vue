<script setup lang="ts">
// The return gallery's Dashboards page (S0224; A-transactions.md Part B, B.1.7): a few invented figures, each a link
// that records its element id in the history entry (`useRecordReturnFocus`, the half S0226's `useDrillLink` will call)
// and opens Transactions; on Back the page focuses that figure once its figures are drawn (`useReturnFocus`), else its
// heading. "Travel" is gone when you come back to it (the figure-gone case); `?slow=1` draws the figures after a
// delay (the slow-source case). Dev only (main.ts; tests/unit/app/galleryBuild.test.ts). Invented data only (INV-23).
// S0227: each figure is a `DrillLink` with its filters (the category's account and its sub-accounts, November 2026),
// so the link opens Transactions with those filters and the "From: Spending · <label>" chip.
import { computed, onBeforeUnmount, ref, useTemplateRef } from 'vue'
import { useRoute } from 'vue-router'

import DrillLink from '../../components/app/filters/DrillLink.vue'
import { returnFocusOf, useReturnFocus } from '../../components/app/returnFocus'
import { parseCivilDate } from '../../domain/brands'
import type { TxnFilters } from '../../domain/transactionFilters'

const route = useRoute()

const FIGURES = [
  { key: 'groceries', label: 'Groceries', amount: '310.00 EUR', account: 'Expenses:Food:Groceries' },
  { key: 'rent', label: 'Rent', amount: '1,200.00 EUR', account: 'Expenses:Home:Rent' },
  {
    key: 'travel',
    label: 'Travel',
    amount: '95.00 EUR',
    account: 'Expenses:Travel',
    note: '(gone when you come back)',
  },
] as const
const NOVEMBER = { from: parseCivilDate('2026-11-01'), to: parseCivilDate('2026-11-30') }
const filtersOf = (account: string): Partial<TxnFilters> => ({
  account: { name: account, match: 'subtree' },
  period: { range: NOVEMBER },
})
const idOf = (key: string) => `drill-spending-${key}`
// The figure this entry recorded is left out when it is Travel's: the figure is gone on return.
const recorded = returnFocusOf(window.history.state)
const figures = computed(() => FIGURES.filter((f) => !(f.key === 'travel' && recorded === idOf('travel'))))

const ready = ref(route.query['slow'] !== '1')
const timer = ready.value ? null : setTimeout(() => (ready.value = true), 800)
onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer)
})
const heading = useTemplateRef<HTMLElement>('heading')
useReturnFocus({ ready: () => ready.value, heading: () => heading.value })
</script>

<template>
  <div class="flex flex-col gap-4 px-8 py-6">
    <h1 ref="heading" tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
      Dashboards
    </h1>
    <section aria-labelledby="spending" class="bg-card shadow-card max-w-md rounded-xl p-4">
      <h2 id="spending" class="mb-2 font-semibold">Spending by category · Nov 2026</h2>
      <p v-if="!ready" role="status" class="text-muted-foreground text-sm">Loading figures…</p>
      <ul v-else class="flex flex-col gap-1">
        <li v-for="f in figures" :key="f.key" class="flex justify-between gap-4">
          <span>{{ f.label }}</span>
          <DrillLink
            :id="idOf(f.key)"
            :filters="filtersOf(f.account)"
            :from="`Spending · ${f.label}`"
            class="tabular-nums"
            >{{ f.label }} {{ f.amount }}<template v-if="'note' in f"> {{ f.note }}</template></DrillLink
          >
        </li>
      </ul>
    </section>
  </div>
</template>
