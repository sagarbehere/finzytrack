<script setup lang="ts">
// The Activity page (S0252, CAP-ACT-PAGE; S-U2 Part A "The Activity page", "Keyboard map", "At 400 px"; boards 1, 3, 7,
// 8; B.4 `features/activity/`): every change Finzytrack saved, newest first, from `changes.list` a page at a time
// (`useCursorPages`), with the outside-change rows the server derives.
// - **Filters** (FilterBar, live after its pause, in the URL: `activityFilters.ts`): the shared period control (default
//   All), the account field (with sub-accounts), Who (You, AI Assistant, the names Activity holds) and Reviewed as
//   fields of one choice, "+ Filter: Breaks a reconciled balance", and a link's entry as a chip. No text field (B.8).
//   With a filter but the period set, a line says outside rows show only without one.
// - **The table** (DataTable, row mode, selectable for ⌘C; two-line cards under 640 px of its width, D7): Status, When,
//   Who, What, Net effect, Reviewed. Enter on an outside row shows its files and the changes on either side; on a
//   change it opens nothing yet (the detail page is U2-6). "Showing X of Y" counts rows, outside rows included
//   (S0252, Decisions); ⌘C's toast counts changes and outside changes apart (S0255).
// - **The set-aside line** (board 8) from the list's `set_aside`.
// - **States** (QueryState's table mode): loading, empty ("No changes yet."), filtered empty with Clear filters, stale,
//   `TRAIL_UNREADABLE` (Try again, Copy diagnostics), `TRAIL_RECORDS_DAMAGED` with "Set aside damaged records…", which
//   asks first (ConfirmDialog, focus on Cancel, INV-16), then calls `changes.set_aside_damaged` as built: "Set aside 2
//   damaged changes." from its own count, or the registry's refusal through the app's error path; the list reads again
//   either way. A trail damaged while rows are on screen offers the same button in the stale strip (S0255).
// - **Refresh** (T6): the list declares `refresh: 'first-page'`, so a new ledger version reads only its first page,
//   after a 1 s trailing pause (`app/ledgerVersions.ts`).
import { useMutation } from '@tanstack/vue-query'
import { computed, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { useApi } from '../../api/client'
import { queryLimitsOf } from '../../api/limits'
import type { ReadParams } from '../../api/keys'
import { useCursorPages } from '../../api/pages'
import EmptyState from '../../components/app/EmptyState.vue'
import AccountFilter from '../../components/app/filters/AccountFilter.vue'
import ChoiceFilter from '../../components/app/filters/ChoiceFilter.vue'
import FilterBar from '../../components/app/filters/FilterBar.vue'
import { useFilters } from '../../components/app/filters/useFilters'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import type { ErrorFacts } from '../../components/app/errorFacts'
import { useConfirm } from '../../components/app/useConfirm'
import { useQueryState } from '../../components/app/useQueryState'
import { showToast } from '../../components/app/useToasts'
import { formatCount } from '../../domain/format'
import { systemTimeZone } from '../../platform/timeZone'
import {
  activityFilters,
  narrowed,
  REVIEWED_CHOICES,
  reviewedOf,
  reviewedValue,
  whoChoices,
  whoOf,
} from './activityFilters'
import { ACTIVITY_CARDS, ACTIVITY_COLUMNS } from './columns'
import { activityBlocks, type BlockCache, type RowView } from './view'

const LIST = '/api/w/{ws}/ops/changes.list' as const
const SET_ASIDE = '/api/w/{ws}/ops/changes.set_aside_damaged' as const
const DAMAGED = 'TRAIL_RECORDS_DAMAGED'

const route = useRoute()
const api = useApi()
const confirm = useConfirm()
const ws = String(route.params['ws'] ?? '')
const zone = systemTimeZone()

const filters = useFilters(activityFilters(zone), { limits: queryLimitsOf(LIST) })
const params = computed((): ReadParams<typeof LIST> => ({ path: { ws }, query: filters.input.value }))
const readKey = computed(() => JSON.stringify(params.value.query))
const pages = useCursorPages(api, LIST, params, { key: (r) => r.id, refresh: 'first-page' })
const state = useQueryState(pages.query, { isEmpty: (rows) => rows.length === 0 })

// The names Activity holds come with the list's first page (T10: never narrowed by the filters); kept while later
// pages, which carry none, are read.
const clients = shallowRef<{ names: readonly string[]; more: number } | null>(null)
watch(
  () => pages.answers.value?.find((a) => a.clients !== null),
  (first) => {
    if (first?.clients != null) clients.value = { names: first.clients, more: first.clients_more ?? 0 }
  },
  { immediate: true },
)
const who = computed(() =>
  whoChoices(clients.value?.names ?? null, clients.value?.more ?? null, filters.values.value.who),
)
/** The set-aside count of the newest page read (undefined before the first answer). */
const setAside = computed(() => {
  const answers = pages.answers.value
  return answers === undefined || answers.length === 0 ? undefined : answers[answers.length - 1]?.set_aside
})
const setAsideLine = computed(() => {
  const n = setAside.value
  if (n === undefined || n === 0) return null
  if (n === null) return 'Finzytrack cannot tell whether damaged records were set aside.'
  return n === 1
    ? '1 change has damaged records set aside. It is not in this list and cannot be undone.'
    : `${formatCount(n)} changes have damaged records set aside. They are not in this list and cannot be undone.`
})

// --- The rows ---------------------------------------------------------------------------------------------------
const opened = shallowRef<ReadonlySet<string>>(new Set())
const cache: BlockCache = new WeakMap()
const blocks = computed(() => activityBlocks(pages.items.value ?? [], zone, opened.value, cache))
const filtered = computed(() => {
  const p = filters.applied.value.period
  return narrowed(filters.applied.value) || !('preset' in p && p.preset === 'all')
})
function onOpen(v: RowView): void {
  // Enter on an outside row shows (or hides) its files and the changes on either side; a change's page is U2-6's
  if (v.outside === null) return
  const next = new Set(opened.value)
  if (next.has(v.row.id)) next.delete(v.row.id)
  else next.add(v.row.id)
  opened.value = next
}
/** ⌘C names each row by its kind: "Copied 12 changes and 2 outside changes." (S0255, BL-0442). */
const CHANGE = { one: 'change', other: 'changes' }
const OUTSIDE = { one: 'outside change', other: 'outside changes' }
const nounOf = (v: RowView) => (v.row.change === null ? OUTSIDE : CHANGE)
const rowLabel = (v: RowView) =>
  v.row.change === null ? `Outside change, ${v.when}` : `${v.row.change.summary}, ${v.when}`

// --- Set aside (board 8) ------------------------------------------------------------------------------------------
const setAsideOp = useMutation({
  mutationFn: () => api.post(SET_ASIDE, { path: { ws } }, undefined),
  onSuccess: (answer) => {
    const n = answer.data.moved
    showToast({ tone: 'success', title: `Set aside ${formatCount(n)} damaged ${n === 1 ? 'change' : 'changes'}.` })
  },
  onSettled: () => {
    // the list reads again either way: the records moved stay moved (`TRAIL_SET_ASIDE_FAILED`), and a trail that cannot
    // be read shows its own card
    void pages.query.refetch()
  },
})
const errorAction = (facts: ErrorFacts) => (facts.code === DAMAGED ? 'Set aside damaged records…' : null)
async function onSetAside(): Promise<void> {
  if (setAsideOp.isPending.value) return
  const yes = await confirm({
    title: 'Set aside the damaged change records?',
    body: 'Finzytrack moves them out of the activity list into a folder beside it. Nothing is deleted, and nothing in your ledger changes. The changes they belong to can no longer be undone.',
    action: 'Set aside',
  })
  if (yes) setAsideOp.mutate()
}

// --- Keys ---------------------------------------------------------------------------------------------------------
const bar = useTemplateRef<{ focusText(): void }>('bar')
const table = useTemplateRef<{ activeCell(): HTMLElement | null }>('table')
function focusFilter(): void {
  bar.value?.focusText()
}
function toTable(): void {
  table.value?.activeCell()?.focus()
}
function clearFilters(): void {
  filters.clear()
  focusFilter()
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <div>
      <div class="flex items-baseline gap-3">
        <h1 tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">Activity</h1>
        <UpdatingNote :updating="state.updating.value" />
      </div>
      <p class="text-muted-foreground mt-0.5">{{ route.meta.description }}</p>
    </div>
    <FilterBar ref="bar" :filters="filters" :search="false" label="Filter changes" @submit="toTable">
      <template #account="{ focusChip }">
        <AccountFilter :filters="filters" :ws="ws" :focus-chip="focusChip" />
      </template>
      <template #fields>
        <ChoiceFilter
          label="Who"
          :choices="who.choices"
          :value="who.value"
          :note="who.note"
          @change="(v) => filters.set({ who: whoOf(v) })"
        />
        <ChoiceFilter
          label="Reviewed"
          :choices="REVIEWED_CHOICES"
          :value="reviewedValue(filters.values.value.reviewed)"
          @change="(v) => filters.set({ reviewed: reviewedOf(v) })"
        />
      </template>
    </FilterBar>
    <p v-if="narrowed(filters.applied.value)" class="text-muted-foreground text-sm">
      Outside changes show only with no filter but the period.
    </p>
    <p v-if="setAsideLine !== null" class="bg-card shadow-card rounded-lg px-3.5 py-2.5 text-sm">{{ setAsideLine }}</p>
    <QueryState
      :state="state"
      noun="activity list"
      :columns="ACTIVITY_COLUMNS.length"
      table
      class="min-h-72 flex-1"
      :error-action="errorAction"
      :error-action-busy="setAsideOp.isPending.value"
      @error-action="onSetAside"
    >
      <template #table>
        <DataTable
          ref="table"
          class="min-h-72 flex-1"
          label="Changes"
          :columns="ACTIVITY_COLUMNS"
          :blocks="blocks"
          :total="pages.total.value"
          :noun="CHANGE"
          :noun-of="nounOf"
          :read-key="readKey"
          :state="state"
          :paging="pages.paging.value"
          :cards="ACTIVITY_CARDS"
          :on-open="onOpen"
          :row-label="rowLabel"
          :focus-filter="focusFilter"
          selectable
        >
          <template #empty>
            <EmptyState
              v-if="filtered"
              title="No changes match these filters."
              body="Clear a filter or choose a longer period."
              action="Clear filters"
              @action="clearFilters"
            />
            <EmptyState v-else title="No changes yet." body="Changes you or an agent save appear here." />
          </template>
        </DataTable>
      </template>
    </QueryState>
  </div>
</template>
