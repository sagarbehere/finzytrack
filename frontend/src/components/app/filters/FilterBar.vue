<script setup lang="ts" generic="Vs extends BarValues">
// The filter bar (S0227; A-transactions.md Part A "Filter bar", Part B B.1.6, B.1.7; board `Main` of the approved mock-up;
// visual-language §8): one row, wrapping, in this order: the drill-down's "From: <label>" chip (B.1.7: before the
// filters; × removes only it), the period control with its range, the text field ("Payee, narration, memo,
// metadata…", `/` from the table focuses it, Enter moves on to the table through `submit`), the account field (a
// slot: `AccountFilter`, S0241; it gets `focusChip(id)`, to put focus on a chip's × once a pick made it), one chip per
// other filter with × ("Remove filter: Tag #household"), "+ Filter" (a form whose choices come from the ledger takes them
// from `choices` by the field's id, and is left out while it has none: "Account type", S0241),
// then the page's own items (the `end` slot: "Showing 100 of 4,213"). Every control is a Tab stop before the table
// (INV-33). After a chip's ×, focus goes to the next chip's ×, else "+ Filter". It draws `useFilters`' values and asks
// it for every change; the URL and the read follow after its pause. User text in a chip is drawn as text.
// S0252 (the Activity page): `search: false` leaves the text field out (Activity has no free-text filter, S-U2 B.8), and
// the `fields` slot, after the account field, holds a page's own choice fields (Who ▾, Reviewed ▾); `/` then focuses the
// bar's first control. S0329 (the Accounts page): `searchLabel` and `searchPlaceholder` name the text field for a page
// that searches something else ("Find an account (name, account number…)"); Transactions' words by default; and
// `add-filter: false` leaves "+ Filter" out (A-accounts MR2: each of its filters has a plainer home there).
import { Search, X } from '@lucide/vue'
import { computed, nextTick, ref, useId } from 'vue'

import type { Period } from '../../../domain/dates'
import IconButton from '../IconButton.vue'
import { KEYS } from '../keyActions'
import { ariaKeys, keysText } from '../keyGroups'
import { useTablePort } from '../table/tablePort'
import AddFilter from './AddFilter.vue'
import type { MenuChoice } from '../../../domain/filters'
import type { BarValues, MenuEntry } from './types'
import PeriodControl from './PeriodControl.vue'
import type { UseFilters } from './useFilters'

const props = withDefaults(
  defineProps<{
    filters: UseFilters<Vs>
    label?: string
    /** The free-text field is drawn (S0252: Activity has none). */
    search?: boolean
    /** The choices of the forms whose choices the page gives (`pageChoices`), by field id. */
    choices?: Readonly<Record<string, readonly MenuChoice[]>>
    /** The text field's name and placeholder (S0329: the Accounts page finds accounts); Transactions' by default. */
    searchLabel?: string
    searchPlaceholder?: string
    /** "+ Filter" is drawn (S0329: the Accounts page has none, A-accounts MR2). */
    addFilter?: boolean
  }>(),
  {
    label: 'Filters',
    search: true,
    choices: () => ({}),
    searchLabel: 'Search payee, narration, memo and metadata',
    searchPlaceholder: 'Payee, narration, memo, metadata…',
    addFilter: true,
  },
)
const emit = defineEmits<{ submit: [] }>()
defineSlots<{
  /** The account field; `focusChip(id)` puts focus on that chip's × once it is drawn. */
  account?: (scope: { focusChip: (id: string) => void }) => unknown
  /** A page's own choice fields, after the account field (S0252). */
  fields?: () => unknown
  end?: () => unknown
}>()

const uid = useId()
const textId = `${uid}-text`
const addId = `${uid}-add`
const chipButtonId = (id: string) => `${uid}-chip-${id}`

const values = computed(() => props.filters.values.value)
const fromChip = computed(() => props.filters.chips.value.find((c) => c.id === 'from') ?? null)
const chips = computed(() => props.filters.chips.value.filter((c) => c.id !== 'from'))
const entries = computed((): MenuEntry[] =>
  props.filters.menu.value.flatMap((f) => {
    const menu = f.menu
    if (menu === undefined) return []
    if (!menu.inputs.some((i) => i.pageChoices === true)) return [{ id: f.id, menu }]
    const given = props.choices[f.id] ?? []
    // a form whose choices the page gives is offered only while there are some (the ledger's kinds once read)
    if (given.length === 0) return []
    const inputs = menu.inputs.map((i) => (i.pageChoices === true ? { ...i, choices: given } : i))
    return [{ id: f.id, menu: { ...menu, inputs } }]
  }),
)
const text = ref<HTMLInputElement | null>(null)
const bar = ref<HTMLElement | null>(null)

/** Asks the filters for a change of the bar's own fields or a chip's. The cast is the generic's: vue-tsc needs it,
 * while the lint, which reads this component's `Vs` as unconstrained, calls it unnecessary. */
const set = (patch: Record<string, unknown>, options?: { typing?: boolean }) => {
  // eslint-disable-next-line @typescript-eslint/no-unnecessary-type-assertion -- vue-tsc needs it (see above)
  props.filters.set(patch as Partial<Vs>, options)
}
// The table's ⌘F (the key registry's `table.filter`; S1027: `/` retired, JA-24), in the platform's words (the table
// port says which: the page's table and this bar share it).
const port = useTablePort()
const FILTER_KEY = keysText(KEYS.table.filter, port.apple)
const FILTER_ARIA = ariaKeys(KEYS.table.filter, port.apple)
/** Enter in the search field submits the filter (a field's own Enter). */
function onTextKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: Enter in a one-line field submits it
  if (e.key !== 'Enter') return
  e.preventDefault()
  emit('submit')
}
function onText(e: Event): void {
  const v = (e.target as HTMLInputElement).value
  set({ search: v === '' ? undefined : v }, { typing: true })
}
function onPeriod(period: Period): void {
  set({ period })
}
function onAdd(id: string, value: unknown): void {
  set({ [id]: value })
}
function remove(id: string): void {
  const order = [fromChip.value, ...chips.value].flatMap((c) => (c === null ? [] : [c.id]))
  const next = order[order.indexOf(id) + 1]
  props.filters.remove(id)
  void nextTick(() => {
    const el = next === undefined ? null : document.getElementById(chipButtonId(next))
    ;(el ?? document.getElementById(addId)?.querySelector('button') ?? null)?.focus()
  })
}

/** Puts focus on the × of the chip of field `id` (after the account field's pick made it), once it is drawn. */
function focusChip(id: string): void {
  void nextTick(() => {
    document.getElementById(chipButtonId(id))?.focus()
  })
}

/** Puts focus in the text field (the page's `/`); without one, on the bar's first control (S0252). */
function focusText(): void {
  if (text.value === null) {
    bar.value?.querySelector<HTMLElement>('button:not([disabled]), input:not([disabled])')?.focus()
    return
  }
  text.value.focus()
  text.value.select()
}
defineExpose({ focusText })
</script>

<template>
  <div ref="bar" role="search" :aria-label="props.label" class="flex flex-wrap items-center gap-2">
    <span
      v-if="fromChip !== null"
      class="bg-chip text-chip-foreground inline-flex items-center gap-1 rounded-full py-0.5 pr-0.5 pl-2.75 text-[13px] font-medium"
    >
      {{ fromChip.text }}
      <IconButton
        :id="chipButtonId(fromChip.id)"
        size="icon-sm"
        :label="`Remove ${fromChip.text}`"
        class="text-chip-foreground size-6 rounded-full"
        @click="remove(fromChip.id)"
        ><X aria-hidden="true"
      /></IconButton>
    </span>
    <PeriodControl :period="values.period" :today="props.filters.today()" @change="onPeriod" />
    <div v-if="props.search" class="relative w-70 max-w-full">
      <Search
        aria-hidden="true"
        class="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2"
      />
      <input
        :id="textId"
        ref="text"
        type="search"
        :aria-label="props.searchLabel"
        :aria-keyshortcuts="FILTER_ARIA"
        :placeholder="props.searchPlaceholder"
        autocomplete="off"
        :value="values.search ?? ''"
        class="border-input bg-card placeholder:text-muted-foreground h-8 w-full min-w-0 rounded-lg border pr-8 pl-8.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        @input="onText"
        @blur="props.filters.endTyping()"
        @keydown="onTextKey"
      />
      <kbd
        aria-hidden="true"
        class="text-muted-foreground bg-card pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 rounded border px-1.5 text-[11px] leading-4 font-medium"
        >{{ FILTER_KEY }}</kbd
      >
    </div>
    <slot name="account" v-bind="{ focusChip }" />
    <slot name="fields" />
    <span
      v-for="c in chips"
      :key="c.id"
      class="bg-chip text-chip-foreground inline-flex items-center gap-1 rounded-full py-0.5 pr-0.5 pl-2.75 text-[13px] font-medium"
    >
      {{ c.text }}
      <IconButton
        :id="chipButtonId(c.id)"
        size="icon-sm"
        :label="`Remove filter: ${c.text}`"
        class="text-chip-foreground size-6 rounded-full"
        @click="remove(c.id)"
        ><X aria-hidden="true"
      /></IconButton>
    </span>
    <span v-if="props.addFilter" :id="addId" class="contents"><AddFilter :entries="entries" @add="onAdd" /></span>
    <slot name="end" />
  </div>
</template>
