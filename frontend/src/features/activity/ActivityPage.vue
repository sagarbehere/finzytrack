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
// - **Marks** (S0257, U2-7; CAP-ACT-REVIEWED; D1, D2): ⌥R "Looks right" (and the row's ⋯ menu) marks the active change
//   by its id; the pill goes and focus stays (`useMarkReviewed`); a stale list sends nothing and says "Try again first:
//   the list may be out of date."; an outside row or a reviewed change sends nothing. "Mark all reviewed (N)" in the
//   bar, while Reviewed is "Not reviewed" (not with "Breaks a reconciled balance", which it would leave whole) and the
//   list has rows: one call with the list's own filters, through the newest change on screen, leaving the changes that
//   broke a reconciled balance (`review.ts`); disabled while a mark runs, while the list is stale and while the rows
//   on screen are another filter's (the new filter's first page reads). Its toast tells the server's counts. ⌥N moves
//   to the next loaded change not reviewed (also in the ⋯ menu, so the key has a visible item, INV-33).
import { useMutation } from '@tanstack/vue-query'
import { computed, nextTick, onBeforeUnmount, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { useApi } from '../../api/client'
import type { ActivityRow } from '../../api/schemas'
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
import type { RowMenuItem } from '../../components/app/table/RowMenu.vue'
import type { PageKey } from '../../components/app/table/types'
import { Button } from '../../components/ui/button'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import type { ErrorFacts } from '../../components/app/errorFacts'
import { useConfirm } from '../../components/app/useConfirm'
import { useQueryState } from '../../components/app/useQueryState'
import { showToast } from '../../components/app/useToasts'
import { formatCount } from '../../domain/format'
import { nowMs } from '../../platform/clock'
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
import { markAllBody, markAllLabel, nextNotReviewed, shownReviewed } from './review'
import { useMarkReviewed } from './useMarkReviewed'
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

// --- Marks (S0257) -------------------------------------------------------------------------------------------------
const mark = useMarkReviewed(ws, pages.queryKey)
// When the read of the rows on screen started: a change this page marked after it shows reviewed (`shownReviewed`); a
// read started after the mark's answer says what the server holds. A next page is not counted (its rows are new).
// Rows another filter's cache gives back (fix round 1, verifier F1) were read before the last read started: their
// time is when they were stored (`dataUpdatedAt`), so a mark made after them still shows.
let fetchStartedAt = 0
const shownReadStart = shallowRef(0)
watch(
  () => pages.query.isFetching.value,
  (fetching) => {
    if (fetching) fetchStartedAt = nowMs()
  },
  { immediate: true },
)
watch(
  () => pages.answers.value,
  () => {
    const stored = pages.query.dataUpdatedAt.value
    shownReadStart.value = stored < fetchStartedAt ? stored : fetchStartedAt
  },
)
// a list a mark here changed reads its first page again when next shown (another filter, or back to the page)
watch(
  () => pages.queryKey.value,
  (_now, before) => {
    mark.leave(before)
  },
)
onBeforeUnmount(() => {
  mark.leave(pages.queryKey.value)
})
const patched = new WeakMap<ActivityRow, ActivityRow>()
/** The rows as the page shows them: a change marked here since the read, reviewed. */
const rows = computed((): readonly ActivityRow[] =>
  (pages.items.value ?? []).map((r) => {
    const c = r.change
    if (c === null || c.reviewed === true || shownReviewed(c, mark.marks.value, shownReadStart.value) !== true) return r
    const held = patched.get(r)
    if (held !== undefined) return held
    const row = { ...r, change: { ...c, reviewed: true } }
    patched.set(r, row)
    return row
  }),
)
const stale = computed(() => state.stale.value !== null)
const STALE_TEXT = 'Try again first: the list may be out of date.'
/** ⌥R "Looks right" on a row: its change, unless it has none, is reviewed already or the list is stale. */
function looksRight(v: RowView | null): void {
  const c = v?.row.change ?? null
  if (c === null || c.reviewed === true) return
  if (stale.value) {
    showToast({ tone: 'info', title: STALE_TEXT })
    return
  }
  mark.markOne(c.change_id)
}
function nextOne(v: RowView | null): void {
  const id = nextNotReviewed(rows.value, v?.row.id ?? null, mark.marks.value, shownReadStart.value)
  if (id === null) {
    showToast({ tone: 'info', title: 'No other loaded change needs a review.' })
    return
  }
  void table.value?.activateBlock(id)
}
const LOOKS_RIGHT = { key: 'r', alt: true } as const
const NEXT = { key: 'n', alt: true } as const
const keys: readonly PageKey<RowView>[] = [
  {
    key: LOOKS_RIGHT,
    label: 'Looks right: mark the change reviewed',
    run: ({ block }) => {
      looksRight(block)
    },
  },
  {
    key: NEXT,
    label: 'Next change not reviewed',
    run: ({ block }) => {
      nextOne(block)
    },
  },
]
function rowMenu(v: RowView): readonly RowMenuItem[] {
  if (v.row.change === null)
    return [
      {
        label: v.outside?.details == null ? 'Show the files' : 'Hide the files',
        run: () => {
          onOpen(v)
        },
      },
    ]
  return [
    {
      label: 'Looks right',
      keys: LOOKS_RIGHT,
      disabled: v.row.change.reviewed === true || stale.value || mark.busy.value,
      run: () => {
        looksRight(v)
      },
    },
    {
      label: 'Next not reviewed',
      keys: NEXT,
      run: () => {
        nextOne(v)
      },
    },
  ]
}
// Mark all reviewed (N): while Reviewed is "Not reviewed" and rows are listed
const markAllShown = computed(
  () =>
    filters.applied.value.reviewed === false &&
    filters.applied.value.flagged === undefined &&
    state.kind.value === 'data',
)
const markAllBlocked = computed(() => mark.busy.value || stale.value || pages.placeholder.value)
/** Mark all's N: the list's count, less the changes on screen this page marked since the list was read (fix round 1,
 * verifier F3: after ⌥R on the "Not reviewed" list the server holds one fewer). */
const markAllCount = computed(() => {
  const total = pages.total.value
  if (total === null) return null
  const markedHere = (pages.items.value ?? []).filter((r) => {
    const c = r.change
    return c !== null && c.reviewed !== true && shownReviewed(c, mark.marks.value, shownReadStart.value) === true
  }).length
  return Math.max(0, total - markedHere)
})
// the button keeps focus while it is blocked (`aria-disabled`, never `disabled`, which drops focus to the page: fix
// round 1, verifier F2); a press then sends nothing
function onMarkAll(): void {
  if (mark.refusedBusy()) return
  if (stale.value) {
    showToast({ tone: 'info', title: STALE_TEXT })
    return
  }
  if (pages.placeholder.value) return
  const body = markAllBody(filters.input.value, pages.items.value ?? [])
  if (body !== null) mark.markAll(body)
}
const markAllButton = useTemplateRef<{ $el: HTMLElement }>('markAll')
// the button leaves (the mark emptied the list, or a filter changed) while it has focus: focus to the page's heading
watch(
  markAllShown,
  (shown) => {
    if (shown || markAllButton.value?.$el.contains(document.activeElement) !== true) return
    void nextTick(() => {
      heading.value?.focus()
    })
  },
  { flush: 'pre' },
)

// --- The rows ---------------------------------------------------------------------------------------------------
const opened = shallowRef<ReadonlySet<string>>(new Set())
const cache: BlockCache = new WeakMap()
const blocks = computed(() => activityBlocks(rows.value, zone, opened.value, cache))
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
const table = useTemplateRef<{ activeCell(): HTMLElement | null; activateBlock(id: string): Promise<boolean> }>('table')
const heading = useTemplateRef<HTMLElement>('heading')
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
        <h1 ref="heading" tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
          Activity
        </h1>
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
      <template #end>
        <Button
          v-if="markAllShown"
          ref="markAll"
          variant="outline"
          size="sm"
          :aria-disabled="markAllBlocked ? 'true' : undefined"
          :aria-busy="mark.busy.value ? 'true' : undefined"
          class="aria-disabled:opacity-50"
          @click="onMarkAll"
        >
          {{ markAllLabel(markAllCount) }}
        </Button>
      </template>
    </FilterBar>
    <p aria-live="polite" class="sr-only">{{ mark.live.value }}</p>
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
          :row-menu="rowMenu"
          :keys="keys"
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
