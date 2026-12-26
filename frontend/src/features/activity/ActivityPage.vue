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
//   change (S0263, U2-6) it opens the change's page, and Back returns focus to that row. A record by a newer Finzytrack
//   is a row of its own ("Recorded by a newer Finzytrack", BL-0446). "Showing X of Y changes" counts changes, never outside rows
//   (S0310, BL-0445: the loaded change rows against the list's `total_changes`); ⌘C's toast counts changes and outside changes apart (S0255).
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
//   on screen are another filter's (the new filter's first page reads). Its toast tells the server's counts. ⌥J moves
//   to the next loaded change not reviewed (also in the ⋯ menu, so the key has a visible item, INV-33). S0294
//   (BL-0507): the key was ⌥N; ⌥J is "next needing you" on every page and ⌥N "New …" (conventions §5), which this
//   page has not, so ⌥N does nothing here.
// - **S0263 (U2-6):** the ⋯ menu opens with Open and ends with Show Transactions (the change's dates, read from its
//   record when pressed) and Copy link; an entry filter that finds one change opens its page (`useShowInActivity`), and
//   one that finds none says so.
// - **Undo** (S0280, U2-10; Part A "Undo"; D1, D8, T8, T9): ⌥Z (a table key, so never in a filter field) and the ⋯
//   menu's Undo undo the active change through the shell's one undo flow (`requestUndo`: at once, or the Undo
//   preview); focus stays on the row. Undo is not offered (the menu item disabled with its reason under it; ⌥Z says
//   the reason) for a change the server says cannot be undone (`undo_refused`, its words `undoReason`), an outside row
//   ("Outside change, no Undo"), a record by a newer Finzytrack, while the list is stale, and while an undo runs ("Undo
//   is running."). An agent's change also offers "Undo this and every later change by <name>…" (D8: one by one, newest
//   first; `requestUndoChain`, which asks first).
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, nextTick, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { readQuery, useApi } from '../../api/client'
import type { ActivityRow, ListedChange } from '../../api/schemas'
import { partyName } from '../../components/app/party'
import { requestUndo, requestUndoChain, tellUndoBlocked, undoReason, undoRunning, UNDO_RUNNING } from '../changes'
import { queryLimitsOf } from '../../api/limits'
import { newRequestId } from '../../api/requestId'
import type { ReadParams } from '../../api/keys'
import { useCursorPages } from '../../api/pages'
import EmptyState from '../../components/app/EmptyState.vue'
import AccountFilter from '../../components/app/filters/AccountFilter.vue'
import ChoiceFilter from '../../components/app/filters/ChoiceFilter.vue'
import FilterBar from '../../components/app/filters/FilterBar.vue'
import { useDrillLink } from '../../components/app/filters/useDrillLink'
import { useFilters } from '../../components/app/filters/useFilters'
import { useRecordReturnFocus, useReturnFocus } from '../../components/app/returnFocus'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import { KEYS } from '../../components/app/keyActions'
import { chordOf, pageKey } from '../../components/app/keyGroups'
import { useTablePort } from '../../components/app/table/tablePort'
import type { PageKey, RowMenuItem } from '../../components/app/table/types'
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
import { changeRoute } from './changeRoute'
import { ACTIVITY_CARDS, ACTIVITY_COLUMNS, NEWER_WORDS } from './columns'
import { leftCountQuery, markAllBody, markAllLabel, nextNotReviewed, shownReviewed } from './review'
import { markers } from './rows'
import { showTransactions } from './showTransactions'
import { useMarkReviewed } from './useMarkReviewed'
import { NO_CHANGE, useShowInActivity } from './useShowInActivity'
import { activityBlocks, type BlockCache, type RowView } from './view'

const LIST = '/api/w/{ws}/ops/changes.list' as const
const SET_ASIDE = '/api/w/{ws}/ops/changes.set_aside_damaged' as const
const GET = '/api/w/{ws}/ops/changes.get' as const
const DAMAGED = 'TRAIL_RECORDS_DAMAGED'

const route = useRoute()
const router = useRouter()
const api = useApi()
const client = useQueryClient()
const port = useTablePort()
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
const mark = useMarkReviewed(ws)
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
/** The page's keys (the key registry's, `KEYS.activity`): ⌥R, ⌥J, ⌥Z. */
const A = KEYS.activity
/** Why Undo is not offered for change `c` now (null: it is). */
function undoBlocked(c: ListedChange): string | null {
  if (stale.value) return STALE_TEXT
  if (undoRunning.value) return UNDO_RUNNING
  return c.undo_refused === null ? null : undoReason(c.undo_refused, c.undone_by)
}
/** ⌥Z, or the menu's Undo, on a row: its change through the window's undo flow, or the reason it is not offered. */
function undoRow(v: RowView | null): void {
  if (v === null) return
  const c = v.row.change
  if (c === null) {
    showToast({
      tone: 'info',
      title: v.outside === null ? undoReason('newer', null) : 'Outside change, no Undo: it was not made by Finzytrack.',
    })
    return
  }
  const why = undoBlocked(c)
  if (why !== null) {
    tellUndoBlocked(ws, why)
    return
  }
  requestUndo(ws, c.change_id)
}
/** "Undo this and every later change by <agent>…" (D8): only on a change an AI app with a key proposed (S1006: the
 * chain follows the key; a change recorded before keys has none, so it offers Undo of itself only). */
function chainItem(c: ListedChange): RowMenuItem | null {
  const key = c.proposer.key
  if (c.proposer.kind !== 'agent' || key === null || key === '') return null
  const label = partyName(c.proposer)
  const why = stale.value ? STALE_TEXT : undoRunning.value ? UNDO_RUNNING : null
  return {
    label: `Undo this and every later change by ${label}…`,
    disabled: why !== null,
    ...(why === null ? {} : { note: why }),
    run: () => {
      requestUndoChain(ws, { changeId: c.change_id, key, label })
    },
  }
}
const keys: readonly PageKey<RowView>[] = [
  pageKey(A.looks_right, ({ block }: { block: RowView | null }) => {
    looksRight(block)
  }),
  pageKey(A.next_not_reviewed, ({ block }: { block: RowView | null }) => {
    nextOne(block)
  }),
  pageKey(A.undo, ({ block }: { block: RowView | null }) => {
    undoRow(block)
  }),
]
function rowMenu(v: RowView): readonly RowMenuItem[] {
  if (v.row.change === null && v.outside === null)
    return [
      { label: 'Open', run: () => void openChange(v.row.id) },
      { label: 'Copy link', run: () => void copyLink(v.row.id) },
    ]
  if (v.row.change === null)
    return [
      {
        label: v.outside?.details == null ? 'Show the files' : 'Hide the files',
        run: () => {
          onOpen(v)
        },
      },
    ]
  const id = v.row.change.change_id
  const blocked = undoBlocked(v.row.change)
  const chain = chainItem(v.row.change)
  return [
    { label: 'Open', run: () => void openChange(id) },
    {
      label: 'Looks right',
      keys: chordOf(A.looks_right),
      disabled: v.row.change.reviewed === true || stale.value || mark.busy.value,
      run: () => {
        looksRight(v)
      },
    },
    {
      label: 'Next not reviewed',
      keys: chordOf(A.next_not_reviewed),
      run: () => {
        nextOne(v)
      },
    },
    {
      label: 'Undo',
      keys: chordOf(A.undo),
      disabled: blocked !== null,
      ...(blocked === null ? {} : { note: blocked }),
      run: () => {
        undoRow(v)
      },
    },
    ...(chain === null ? [] : [chain]),
    { label: 'Show Transactions', run: () => void openTransactions(id, v.when) },
    { label: 'Copy link', run: () => void copyLink(id) },
  ]
}

// --- A change's page, its link and its transactions (S0263, U2-6) ---------------------------------------------------
const recordReturn = useRecordReturnFocus()
/** The history entry's note of the row a change's page was opened from (Back returns focus to it). */
const RETURN_PREFIX = 'activity-row:'
async function openChange(id: string): Promise<void> {
  const row = rows.value.find((r) => r.change?.change_id === id || r.id === id)
  if (row !== undefined) recordReturn(`${RETURN_PREFIX}${row.id}`)
  await router.push(changeRoute(ws, id))
}
async function copyLink(id: string): Promise<void> {
  const href = router.resolve(changeRoute(ws, id)).href
  const done = await port.copy(new URL(href, window.location.origin).toString())
  showToast(
    done
      ? { tone: 'success', title: 'Copied the link to this change.' }
      : { tone: 'error', title: 'The system did not allow copying.' },
  )
}
const drill = useDrillLink()
/** Show Transactions: the change's record says its dates; a record that lists none says so. */
async function openTransactions(id: string, when: string): Promise<void> {
  let answer
  try {
    answer = await client.query(readQuery(api, GET, { path: { ws }, query: { change_id: id } }))
  } catch {
    return // the app's error path has told it
  }
  const link = showTransactions(answer.change?.entries?.map((e) => e.date) ?? null, when)
  if (link === null) {
    showToast({ tone: 'info', title: 'This change does not list its transactions.' })
    return
  }
  await router.push(drill.to(link.filters, link.from))
}
useReturnFocus({
  ready: () => state.kind.value === 'data' && !pages.placeholder.value,
  heading: () => heading.value,
  focus: async (id) =>
    id.startsWith(RETURN_PREFIX)
      ? ((await table.value?.activateBlock(id.slice(RETURN_PREFIX.length))) ?? false)
      : false,
})
useShowInActivity({
  ws,
  entry: () => filters.applied.value.entry?.hash,
  answer: computed(() =>
    pages.placeholder.value || pages.items.value === undefined
      ? null
      : { rows: pages.items.value, total: pages.total.value },
  ),
})
// Mark all reviewed (N): while Reviewed is "Not reviewed" and rows are listed
const markAllOffered = computed(
  () =>
    filters.applied.value.reviewed === false &&
    filters.applied.value.flagged === undefined &&
    state.kind.value === 'data',
)
// S1027 (the UX red team's UX-11): how many of the listed changes Mark all leaves (those that broke a reconciled
// balance, D2), the server's count for the list's own filters; a failed read leaves the label with no number
const leftCount = useQuery(
  computed(() => ({
    ...readQuery(api, LIST, { path: { ws }, query: leftCountQuery(filters.input.value) }),
    enabled: markAllOffered.value,
    meta: { errors: 'state' as const, refresh: 'first-page' as const },
  })),
)
const leftFlagged = computed((): number | null =>
  leftCount.error.value === null ? (leftCount.data.value?.total_changes ?? null) : null,
)
const markAllBlocked = computed(() => mark.busy.value || stale.value || pages.placeholder.value)
/** Mark all's list count: the list's count, less the changes on screen this page marked since the list was read (fix
 * round 1, verifier F3: after ⌥R on the "Not reviewed" list the server holds one fewer). A change marked here that
 * the row shows as breaking a balance is left out of that correction: the count of those Mark all leaves is read
 * again at once after a mark, and until then it still holds it (S1027). */
const markAllCount = computed(() => {
  const total = pages.total.value
  if (total === null) return null
  const markedHere = (pages.items.value ?? []).filter((r) => {
    const c = r.change
    return (
      c !== null &&
      c.reviewed !== true &&
      shownReviewed(c, mark.marks.value, shownReadStart.value) === true &&
      !markers(c).some((m) => m.id === 'breaks')
    )
  }).length
  return Math.max(0, total - markedHere)
})
/** Shown while offered and it would mark something (S1027, UX-11: a list of only changes it leaves has nothing to
 * mark; focus then goes to the heading, as when the list empties). */
const markAllShown = computed(() => {
  if (!markAllOffered.value) return false
  const total = markAllCount.value
  const left = leftFlagged.value
  return total === null || left === null || total - left > 0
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
/** A filter other than the entry is on (the period included: fix round 1, verifier V4), so "no change wrote it" would
 * not be the whole truth: the filtered empty state says so instead. */
const narrowedBeyondEntry = computed(() => {
  const p = filters.applied.value.period
  return narrowed({ ...filters.applied.value, entry: undefined }) || !('preset' in p && p.preset === 'all')
})
const filtered = computed(() => {
  const p = filters.applied.value.period
  return narrowed(filters.applied.value) || !('preset' in p && p.preset === 'all')
})
function onOpen(v: RowView): void {
  // Enter on an outside row shows (or hides) its files and the changes on either side; on a change (or a record by a
  // newer Finzytrack) it opens the change's page (S0263)
  if (v.outside === null) {
    void openChange(v.row.change?.change_id ?? v.row.id)
    return
  }
  const next = new Set(opened.value)
  if (next.has(v.row.id)) next.delete(v.row.id)
  else next.add(v.row.id)
  opened.value = next
}
/** ⌘C names each row by its kind: "Copied 12 changes and 2 outside changes." (S0255, BL-0442). */
const CHANGE = { one: 'change', other: 'changes' }
const OUTSIDE = { one: 'outside change', other: 'outside changes' }
const nounOf = (v: RowView) => (v.outside !== null ? OUTSIDE : CHANGE)
/** "Showing 100 of 2,413 changes" (S0310, BL-0445): the change rows loaded, against the list's count of changes,
 * read from the page its `total` comes from. */
const counted = computed(() => ({
  counts: (v: RowView) => v.outside === null,
  total: pages.countPage.value?.total_changes ?? null,
  noun: CHANGE,
}))
const rowLabel = (v: RowView) =>
  v.row.change !== null
    ? `${v.row.change.summary}, ${v.when}`
    : v.outside === null
      ? `${NEWER_WORDS}, ${v.when}`
      : `Outside change, ${v.when}`

// --- Set aside (board 8) ------------------------------------------------------------------------------------------
const setAsideOp = useMutation({
  mutationFn: (requestId: string) => api.post(SET_ASIDE, { path: { ws } }, { request_id: requestId }),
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
  if (yes) setAsideOp.mutate(newRequestId())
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
          {{ markAllLabel(markAllCount, leftFlagged) }}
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
          :counted="counted"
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
              v-if="filters.applied.value.entry !== undefined && !narrowedBeyondEntry"
              :title="NO_CHANGE.title"
              :body="NO_CHANGE.body"
              action="Clear filters"
              @action="clearFilters"
            />
            <EmptyState
              v-else-if="filtered"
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
