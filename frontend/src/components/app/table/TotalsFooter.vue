<script setup lang="ts">
// The totals footer (D7's footer; A-transactions.md Part B, B.1.8; S0226): under the table, outside its scroll container,
// the server's exact totals for the **whole** filter (shared-layer §5 `transactions.totals`), read on their own so they
// never hold the rows back (P10). **In plain words** (S1046; A-transactions R2-D35): only when an account is filtered,
// its headline first ("Groceries and sub-accounts: 70.00 EUR", or "Groceries: 70.00 EUR" for an exact match) with the
// help line "Only this account's lines, in every transaction these filters find (not only the rows on screen).";
// then "All lines of these transactions, by account type:", one group per top-level account type in the server's order
// with its amounts per currency; then the count ("4,213 transactions") and "N unbalanced", a button that asks the page
// for the "Unbalanced only" chip (`onUnbalanced`) when N > 0 and the page offers it, else text. Amounts in the text
// colour and with no "+" (a total is no change: conventions §3; R2-D42); "N unbalanced" red when N > 0 (J-D8: what
// fails), in the red the footer always drew (`amount-negative`, red-700 and red-400): the theme's `destructive` red is
// 4.36:1 on the footer's dark background, under WCAG's 4.5:1 for its small text.
// "Totals · computing…" while the totals load or are of another generation than the rows (`totals.ts`); "Could not read
// the totals." with Try again when the read failed; the rows stay either way. Every number is the server's string,
// drawn by `MoneyText` (the one formatter): no arithmetic here (INV-06, EP-23).
import { computed, ref, useTemplateRef, watch } from 'vue'

import { formatCount } from '../../../domain/format'
import { Button } from '../../ui/button'
import MoneyText from '../MoneyText.vue'
import { footerView, type FooterInput } from './totals'

const props = defineProps<
  FooterInput & {
    retrying?: boolean
    /** "N unbalanced" asks the page for the "Unbalanced only" chip (R2-D35); without it the count is text. */
    onUnbalanced?: (() => void) | null
  }
>()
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
  n === 0 ? 'No matching transactions.' : `${formatCount(n)} ${n === 1 ? 'transaction' : 'transactions'}`
const HELP = 'Only this account’s lines, in every transaction these filters find (not only the rows on screen).'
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
      <template v-if="view.headline !== null">
        <span class="ft-totals-account">
          <span class="text-muted-foreground">{{ view.headline.label }}</span>
          <template v-for="a in view.headline.amounts" :key="a.commodity">
            {{ ' ' }}<MoneyText class="font-semibold" :amount="a.total" :commodity="a.commodity" />
          </template>
        </span>
        <span class="ft-totals-help text-muted-foreground basis-full text-xs">{{ HELP }}</span>
      </template>
      <span v-if="view.roots.length > 0" class="ft-totals-roots-label text-muted-foreground"
        >All lines of these transactions, by account type:</span
      >
      <span v-for="g in view.roots" :key="g.root" class="ft-totals-root">
        {{ g.root }}
        <template v-for="a in g.amounts" :key="a.commodity">
          {{ ' ' }}<MoneyText class="font-semibold" :amount="a.total" :commodity="a.commodity" />
        </template>
      </span>
      <span class="flex-1" />
      <span class="text-muted-foreground ft-totals-count">{{ countLabel(view.transactions) }}</span>
      <button
        v-if="view.unbalanced > 0 && props.onUnbalanced != null"
        type="button"
        class="ft-totals-unbalanced text-amount-negative cursor-pointer font-semibold underline underline-offset-2 focus-visible:outline-2"
        @click="props.onUnbalanced?.()"
      >
        {{ formatCount(view.unbalanced) }} unbalanced
      </button>
      <span
        v-else
        class="ft-totals-unbalanced"
        :class="view.unbalanced > 0 ? 'text-amount-negative font-semibold' : 'text-muted-foreground'"
        >{{ formatCount(view.unbalanced) }} unbalanced</span
      >
    </template>
  </div>
</template>
