<script setup lang="ts" generic="T">
// One read's region on a list page (ADR-0035's QueryState; L9-14, BL-0092's read side; S0203, the owner's picks on
// the batch 5 mock-up, 2026-12-01), under the page's filters. What it shows comes from `useQueryState` (INV-12):
// - E6a: data whose last re-read failed stays, under a warning strip "Could not update the <noun>. Showing what was
//   read at 14:32." with Try again (never shown as current, never replaced by an error); for an error Try again
//   cannot mend, the strip adds the server's message and next step and offers Copy diagnostics instead (S0203 V3);
// - E5a: a first read that failed: ErrorState in place of the card;
// - otherwise the card holding one table, its header row (`#head`) kept in every state: E1a skeleton rows while it
//   loads (a hidden "Loading <noun>…" for screen readers, "Still working…" after the display delay, E2a), the
//   `#empty` slot (E4a, an EmptyState) or the data (the default slot); E3 "E3a plus a bar": a thin bar runs across
//   the top of the card while the data on screen is read again (still under `prefers-reduced-motion`), and the page
//   puts `UpdatingNote` beside its title.
// - **Table mode** (`table`; S0233, A-transactions.md B.1.4 "States"): the DataTable is the content. QueryState keeps
//   the stale strip and ErrorState and, in every other state, draws its `#table` slot instead of its own card; the
//   DataTable takes the same view (`state`) and draws skeleton rows under its sticky header, the empty message, "Still
//   working…" and the bar in its own card.
// - S0252: `errorAction` gives a page's own next step for a first read's error (the Activity page's "Set aside damaged
//   records…" for `TRAIL_RECORDS_DAMAGED`), drawn by ErrorState as its primary button; a press emits `errorAction`.
//   S0255: the stale strip offers the same step for a failed re-read's error, before its own buttons.
// Keyboard (INV-33): nothing here takes focus by itself. Try again in the error moves focus to the page's heading
// (`h1` of the enclosing `main`, `tabindex="-1"`) while it reads, and back to Try again if it fails again.
import { TriangleAlert } from '@lucide/vue'
import { computed, nextTick, ref, useId, watch } from 'vue'

import { Button } from '../ui/button'
import { localClock } from '../../domain/dates'
import { useCopyDiagnostics } from './diagnostics'
import DiagnosticsText from './DiagnosticsText.vue'
import { afterMessage, DATA_SAFE, type ErrorFacts } from './errorFacts'
import ErrorState from './ErrorState.vue'
import { STILL_WORKING } from './timing'
import { useTimeZone } from './timeZone'
import type { QueryStateView } from './useQueryState'

const props = withDefaults(
  defineProps<{
    state: QueryStateView<T>
    /** What is read, in the plural: "accounts" ("Loading accounts…", "Could not update the accounts."). */
    noun: string
    /** The table's columns (the skeleton's cells, the empty row's span). */
    columns: number
    /** Skeleton rows while it loads. */
    rows?: number
    /** The heading Try again moves focus to; by default the enclosing `main`'s `h1[tabindex="-1"]`. */
    heading?: (() => HTMLElement | null) | null
    /** The DataTable is the content (its `#table` slot): QueryState draws the stale strip and the error only. */
    table?: boolean
    /** A page's own next step for a first read's error, or null (S0252). */
    errorAction?: ((facts: ErrorFacts) => string | null) | null
    /** That step is under way. */
    errorActionBusy?: boolean
  }>(),
  { rows: 5, heading: null, table: false, errorAction: null, errorActionBusy: false },
)
const emit = defineEmits<{ errorAction: [facts: ErrorFacts] }>()
const zone = useTimeZone()
defineSlots<{
  head(): unknown
  empty(): unknown
  default(props: { data: T }): unknown
  table?(): unknown
}>()

const id = useId()
const root = ref<HTMLElement | null>(null)
/** The error of a re-read that failed while data is on screen (E6a), or null. */
const staleError = computed(() => (props.state.stale.value === null ? null : props.state.error.value))
const staleCopy = useCopyDiagnostics(() => staleError.value)
/** The page's own next step for the stale error, as for a first read's (S0255, BL-0442 F5), or null. */
const staleAction = computed(() =>
  staleError.value === null ? null : (props.errorAction?.(staleError.value.facts) ?? null),
)
const errorState = ref<InstanceType<typeof ErrorState> | null>(null)
let pressed = false

function retryFromError(): void {
  pressed = true
  props.state.retry()
  void nextTick(() => {
    const heading =
      props.heading?.() ?? root.value?.closest('main')?.querySelector<HTMLElement>('h1[tabindex="-1"]') ?? null
    heading?.focus()
  })
}

watch(
  () => props.state.kind.value,
  (kind) => {
    if (kind === 'error' && pressed)
      void nextTick(() => {
        errorState.value?.focusRetry()
      })
    if (kind !== 'idle' && kind !== 'loading') pressed = false
  },
)
</script>

<template>
  <div ref="root" class="flex flex-col gap-3">
    <div
      v-if="props.state.stale.value && props.state.kind.value !== 'error'"
      class="bg-notice-warning text-notice-warning-foreground flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg px-3.5 py-2.5 text-sm"
    >
      <TriangleAlert class="mt-0.5 size-4 shrink-0 self-start" aria-hidden="true" />
      <div role="alert" class="min-w-0 flex-1">
        <p>
          Could not update the {{ props.noun }}. Showing what was read at
          {{ localClock(props.state.stale.value.readAt, zone()) }}.
        </p>
        <!-- S0203 V3: an error Try again cannot mend says what happened and what to do, in the server's words -->
        <p v-if="staleError && !staleError.facts.retryable" class="mt-0.5">
          {{ staleError.facts.message }} {{ afterMessage(staleError.facts.dataSafe, staleError.facts.nextStep) }}
        </p>
        <!-- S0203 V2-1: with Try again too, the safe sentence from the server's flag (the owner, 2026-12-01) -->
        <p v-else-if="staleError?.facts.dataSafe" class="mt-0.5">{{ DATA_SAFE }}</p>
      </div>
      <Button
        v-if="staleError && staleAction !== null"
        variant="outline"
        size="sm"
        :aria-busy="props.errorActionBusy ? 'true' : 'false'"
        @click="props.errorActionBusy ? undefined : emit('errorAction', staleError.facts)"
        >{{ staleAction }}</Button
      >
      <Button
        v-if="!staleError || staleError.facts.retryable"
        variant="outline"
        size="sm"
        :aria-busy="props.state.fetching.value ? 'true' : 'false'"
        @click="props.state.retry()"
        >Try again</Button
      >
      <Button v-else-if="staleCopy.text.value !== null" variant="outline" size="sm" @click="void staleCopy.copy()"
        >Copy diagnostics</Button
      >
      <DiagnosticsText
        v-if="staleCopy.refused.value && staleCopy.text.value !== null"
        :id="`${id}-stale`"
        class="basis-full"
        :text="staleCopy.text.value"
        :copy-key="staleCopy.copyKey"
      />
    </div>
    <ErrorState
      v-if="props.state.kind.value === 'error' && props.state.error.value"
      ref="errorState"
      :error="props.state.error.value.facts"
      :at="props.state.error.value.at"
      :busy="props.state.fetching.value"
      :action="props.errorAction?.(props.state.error.value.facts) ?? null"
      :action-busy="props.errorActionBusy"
      @retry="retryFromError"
      @action="emit('errorAction', props.state.error.value.facts)"
    />
    <slot v-else-if="props.table" name="table" />
    <div
      v-else
      :aria-busy="props.state.kind.value === 'loading' ? 'true' : 'false'"
      class="bg-card shadow-card relative overflow-x-auto rounded-xl"
    >
      <div
        v-if="props.state.updating.value"
        role="progressbar"
        :aria-label="`Updating the ${props.noun}`"
        class="bg-primary/15 absolute inset-x-0 top-0 h-0.75 overflow-hidden"
      >
        <div class="bg-primary motion-safe:animate-reread h-full w-1/3" />
      </div>
      <p role="status" class="sr-only">
        {{ props.state.kind.value === 'loading' ? `Loading ${props.noun}…` : '' }}
      </p>
      <table class="text-table w-full border-collapse">
        <thead>
          <slot name="head" />
        </thead>
        <tbody v-if="props.state.kind.value === 'loading'" aria-hidden="true">
          <tr v-for="row in props.rows" :key="row" class="border-hairline border-t">
            <td v-for="cell in props.columns" :key="cell" class="py-cell-y px-3 first:pl-5.5 last:pr-5.5">
              <span
                class="bg-muted block h-3.5 rounded motion-safe:animate-pulse"
                :class="cell === 1 ? 'w-2/3' : 'w-1/2'"
              />
            </td>
          </tr>
        </tbody>
        <tbody v-else-if="props.state.kind.value === 'empty'">
          <tr class="border-hairline border-t">
            <td :colspan="props.columns"><slot name="empty" /></td>
          </tr>
        </tbody>
        <tbody v-else-if="props.state.kind.value === 'data' && props.state.data.value !== undefined">
          <slot :data="props.state.data.value" />
        </tbody>
      </table>
      <p
        v-if="props.state.kind.value === 'loading' && props.state.slow.value"
        role="status"
        class="text-muted-foreground border-hairline border-t px-5.5 py-2.5 text-sm"
      >
        {{ STILL_WORKING }}
      </p>
    </div>
  </div>
</template>
