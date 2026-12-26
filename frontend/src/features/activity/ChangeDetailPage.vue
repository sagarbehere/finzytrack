<script setup lang="ts">
// A change's page (S0263, S-U2 U2-6; Part A "A change's detail page", "Keyboard map", "At 400 px"; D9, D10; boards 2,
// 3), at `/w/:ws/activity/:changeId`, the stable link an agent gives (INV-13: "findable"). It reads `changes.get` for
// the change and its review mark (fix round 1, verifier V2), and one `changes.list` page of 1,000 rows for ⌥J's order
// and the outside rows (a trail can hold more: the newest only); both are ledger reads with their errors shown here,
// never as toasts.
// - **Header**: "‹ Activity" (back to the list, focus on the row it came from), the summary as the title, then Who
//   (with "saved by" and the "as claimed" note), When, Status (said as the server says it: `detail.ts`), Why (the
//   agent's own words, as text, INV-09) and, for an agent's change, "AI can make mistakes — review output carefully.".
//   "Undoes" links to the change it undid. S0280 (U2-10): Status says "Undone" with "Open the undo", or "Cannot tell
//   whether undone" (`undoneStatus`).
// - **Buttons**: Looks right (⌥R; only while the change's record reads and `changes.get` does not say it is reviewed:
//   fix round 1, verifier V2, V3; S0257's `useMarkReviewed`, the same words),
//   Next not reviewed (⌥J: opens the next change not reviewed, in the list's order, wrapping; ⌥N until S0294, BL-0507,
//   conventions §5), Show Transactions (the change's dates; D5), Copy link. ⌥J is refused while the list read failed
//   ("Try again first: the list may be out of date.") or has not answered ("Still reading …"), and when it finds none
//   in a list that holds only the newest changes it says so. The keys work anywhere on the page but in a field, and
//   are listed under "This page" in `?`.
// - **Undo** (S0280, U2-10; Part A "Undo", ways in 3; D1): the header's Undo (⌥Z, on the page, never in a field)
//   undoes this change through the shell's one undo flow (`requestUndo`: at once, or the Undo preview); focus stays on
//   the button, which keeps it while disabled (`aria-disabled`). It is shown disabled, with its reason under the
//   buttons, when the server says the change cannot be undone (`undo_refused`, `undoReason`) and while an undo runs.
// - **Then** ChangeView, and "Files: …", each followed by "(changed outside Finzytrack since)" when the list's outside
//   row after the change names it.
// - **States**: loading (after the display delay), not found (`CHANGE_NOT_FOUND`: `detail.ts`'s words, Go to
//   Activity), another error (ErrorState, Try again), a record by a newer Finzytrack, a record that cannot be read
//   (the status alone), Cannot tell with D10's "Check the ledger: show these transactions".
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, onBeforeUnmount, onMounted, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'

import { readQuery, useApi } from '../../api/client'
import type { ActivityRow } from '../../api/schemas'
import ChangeView from '../../components/app/change/ChangeView.vue'
import { factsOf } from '../../components/app/errorFacts'
import ErrorState from '../../components/app/ErrorState.vue'
import { useDrillLink } from '../../components/app/filters/useDrillLink'
import { KEYS } from '../../components/app/keyActions'
import { actionFor, ariaKeys, keysText, useKeyGroup } from '../../components/app/keyGroups'
import { useTablePort } from '../../components/app/table/tablePort'
import { imeKey, isTypingTarget } from '../../components/app/typing'
import { useLoadingLook } from '../../components/app/useLoadingLook'
import { showToast } from '../../components/app/useToasts'
import { Button } from '../../components/ui/button'
import { localMinute } from '../../domain/dates'
import { nowMs } from '../../platform/clock'
import { systemTimeZone } from '../../platform/timeZone'
import { changeRoute } from './changeRoute'
import { requestUndo, tellUndoBlocked, undoReason, undoRunning, UNDO_RUNNING } from '../changes'
import { detailStatus, NOT_FOUND, undoneStatus, whoLines } from './detail'
import { WhoText } from './WhoText'
import { reviewMark } from './rows'
import { nextNotReviewed } from './review'
import { showTransactions } from './showTransactions'
import { useMarkReviewed } from './useMarkReviewed'

const GET = '/api/w/{ws}/ops/changes.get' as const
const LIST = '/api/w/{ws}/ops/changes.list' as const
/** The most rows one list read holds (the operation's own limit); the trail may hold more (verifier V2). */
const READ_LIMIT = 1000
const STALE_TEXT = 'Try again first: the list may be out of date.'
const AI_LINE = 'AI can make mistakes — review output carefully.'

const route = useRoute()
const router = useRouter()
const api = useApi()
const port = useTablePort()
const zone = systemTimeZone()
const ws = String(route.params['ws'] ?? '')
const changeId = computed(() => String(route.params['changeId'] ?? ''))

const record = useQuery(
  computed(() => ({
    ...readQuery(api, GET, { path: { ws }, query: { change_id: changeId.value } }),
    meta: { errors: 'state' as const },
  })),
)
const list = useQuery({
  ...readQuery(api, LIST, { path: { ws }, query: { limit: READ_LIMIT } }),
  meta: { errors: 'state' as const, refresh: 'first-page' as const },
})

const answer = computed(() => {
  const a = record.data.value
  return a !== undefined && a.change_id === changeId.value ? a : null
})
const loading = useLoadingLook(() => answer.value === null && record.isFetching.value)
const error = computed(() => (record.error.value === null ? null : factsOf(record.error.value)))
// an id outside the change-id rule names no change either (the server refuses it before any read)
const notFound = computed(() => error.value?.code === 'CHANGE_NOT_FOUND' || error.value?.code === 'VALIDATION_FAILED')
const change = computed(() => answer.value?.change ?? null)
const status = computed(() => (answer.value === null ? null : detailStatus(answer.value)))
const when = computed(() => (change.value === null ? null : (localMinute(change.value.at, zone) ?? change.value.at)))
const who = computed(() => (change.value === null ? null : whoLines(change.value)))
const agent = computed(() => change.value?.proposer.kind === 'agent')
const undoneLine = computed(() => (answer.value === null ? null : undoneStatus(answer.value)))
/** ChangeView's outcome (S1027, UX-5: a saved change since undone, or that cannot tell whether it is, speaks in the
 * past of the balance it broke). */
const viewOutcome = computed(() => {
  const a = answer.value
  if (a === null || a.status !== 'applied') return a?.status === 'not_applied' ? 'not-saved' : 'unknown'
  return a.undone === true ? 'undone' : a.undone === null ? 'undo-unknown' : 'saved'
})

// --- Undo (S0280) ----------------------------------------------------------------------------------------------------
/** Why Undo is not offered now (null: it is). */
const undoBlocked = computed((): string | null => {
  const a = answer.value
  if (a === null) return null
  if (undoRunning.value) return UNDO_RUNNING
  return a.undo_refused === null ? null : undoReason(a.undo_refused, a.undone_by)
})
function undo(): void {
  if (answer.value === null) return
  const why = undoBlocked.value
  if (why !== null) {
    tellUndoBlocked(ws, why)
    return
  }
  requestUndo(ws, changeId.value)
}

// --- The review mark and ⌥J (S0257's marks) -------------------------------------------------------------------------
const mark = useMarkReviewed(ws)
const rows = computed((): readonly ActivityRow[] => list.data.value?.items ?? [])
const listFailed = computed(() => list.error.value !== null)
// When the read of the change on screen started (fix round 2, verifier R2-F2; ActivityPage's `shownReadStart`): a read
// started before a mark this page made may hold the trail before it, so the mark shows over its answer. A read given
// back from the cache was made before the last one started: its time is when it was stored.
let readStartedAt = 0
const shownReadStart = shallowRef(0)
watch(
  () => record.isFetching.value,
  (fetching) => {
    if (fetching) readStartedAt = nowMs()
  },
  { immediate: true },
)
watch(
  () => record.dataUpdatedAt.value,
  (stored) => {
    shownReadStart.value = stored < readStartedAt ? stored : readStartedAt
  },
  { immediate: true },
)
/** The change's review mark (fix round 1, verifier V2): `changes.get`'s own, never inferred from the list read (a
 * change it does not hold is not "reviewed"); a mark this page made after that read started shows at once. */
const reviewed = computed((): boolean | null => {
  const a = answer.value
  if (a === null) return null
  const at = mark.marks.value.get(a.change_id)
  return at !== undefined && at > shownReadStart.value ? true : a.reviewed
})
const pill = computed(() => (answer.value === null ? null : reviewMark({ reviewed: reviewed.value })))
/** The change's files changed outside Finzytrack after it (the list's outside rows that follow it). */
const changedOutside = computed(() => {
  const out = new Set<string>()
  for (const r of rows.value)
    for (const f of r.outside?.files ?? []) if (f.last_change === changeId.value) out.add(f.path)
  return out
})
/** Looks right is offered, and ⌥R acts, only while the change's record reads and it is not known reviewed (fix
 * round 1, verifier V3: a key never does what no button offers). */
const canMark = computed(() => change.value !== null && reviewed.value !== true)

function looksRight(): void {
  if (!canMark.value || mark.refusedBusy()) return
  mark.markOne(changeId.value)
}
function nextOne(): void {
  // fix round 1 (verifier V6): never "none" from a list not read yet
  if (list.data.value === undefined && !listFailed.value) {
    showToast({ tone: 'info', title: 'Still reading the activity list. Try again in a moment.' })
    return
  }
  if (listFailed.value) {
    showToast({ tone: 'info', title: STALE_TEXT })
    return
  }
  const id = nextNotReviewed(rows.value, changeId.value, mark.marks.value, list.dataUpdatedAt.value)
  if (id === null) {
    // fix round 1 (verifier V2): one read holds the newest changes only; older ones are not claimed
    const more = list.data.value?.next_cursor != null
    showToast({
      tone: 'info',
      title: more
        ? 'No other change among the newest ones needs a review. Open Activity for older changes.'
        : 'No other change needs a review.',
    })
    return
  }
  void router.push(changeRoute(ws, id))
}

// --- Show Transactions, Copy link, Back -----------------------------------------------------------------------------
const drill = useDrillLink()
const shownTransactions = computed(() => {
  const c = change.value
  return c === null || when.value === null ? null : showTransactions(c.entries?.map((e) => e.date) ?? null, when.value)
})
const transactionsTo = computed((): RouteLocationRaw | null => {
  const s = shownTransactions.value
  return s === null ? null : drill.to(s.filters, s.from)
})
async function copyLink(): Promise<void> {
  const href = router.resolve(changeRoute(ws, changeId.value)).href
  const done = await port.copy(new URL(href, window.location.origin).toString())
  showToast(
    done
      ? { tone: 'success', title: 'Copied the link to this change.' }
      : { tone: 'error', title: 'The system did not allow copying.' },
  )
}
const listRoute = { name: 'activity', params: { ws } } as const
/** Back to the list: by the history when the page was opened from it (so focus returns to its row), else to it. */
function back(): void {
  const before = (window.history.state as { back?: unknown } | null)?.back
  const listPath = router.resolve(listRoute).path
  if (typeof before === 'string' && before.split('?')[0] === listPath) router.back()
  else void router.push(listRoute)
}

// --- Keys (INV-33) --------------------------------------------------------------------------------------------------
// The page's keys are the key registry's (`KEYS.change`): ⌥R, ⌥J, ⌥Z.
const K = KEYS.change
const PAGE_KEYS = [K.looks_right, K.next_not_reviewed, K.undo]
useKeyGroup(() => ({
  name: 'This page',
  rows: PAGE_KEYS.map((a) => ({ what: a.words, keys: keysText(a, port.apple) })),
}))
const root = useTemplateRef<HTMLElement>('root')
function onKey(e: KeyboardEvent): void {
  if (e.defaultPrevented || e.isComposing || imeKey(e) || isTypingTarget(e.target)) return
  // focus on the page (or nowhere): never in a dialog, a menu or the shell's bars
  const onPage = e.target === document.body || (e.target instanceof Node && root.value?.contains(e.target) === true)
  if (!onPage) return
  const action = actionFor(e, PAGE_KEYS, port.apple)
  if (action === K.looks_right) {
    e.preventDefault()
    looksRight()
  } else if (action === K.next_not_reviewed) {
    e.preventDefault()
    nextOne()
  } else if (action === K.undo) {
    e.preventDefault()
    undo()
  }
}
onMounted(() => {
  window.addEventListener('keydown', onKey)
  // a page opened from outside it (the band's Review, the list, a link): focus to its title, so its keys work at once
  void nextTick(() => {
    if (root.value?.contains(document.activeElement) !== true) heading.value?.focus()
  })
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
})
const heading = useTemplateRef<HTMLElement>('heading')
watch(changeId, () => {
  heading.value?.focus()
})
</script>

<template>
  <div ref="root" class="flex min-w-0 flex-col gap-4">
    <div class="flex flex-col gap-1">
      <div>
        <Button variant="link" size="sm" class="px-0" @click="back">‹ Activity</Button>
      </div>
      <h1
        ref="heading"
        tabindex="-1"
        class="text-page-title tracking-title font-bold [overflow-wrap:anywhere] focus-visible:outline-2"
      >
        {{ change?.summary ?? (status?.text === 'Recorded by a newer Finzytrack' ? status.text : 'A change') }}
      </h1>
    </div>
    <p aria-live="polite" class="sr-only">{{ mark.live.value }}</p>

    <div v-if="notFound" class="bg-card shadow-card flex flex-col items-start gap-2 rounded-xl p-5">
      <p class="font-semibold">{{ NOT_FOUND.title }}</p>
      <p class="text-muted-foreground text-sm">{{ NOT_FOUND.body }}</p>
      <Button variant="outline" size="sm" @click="router.push(listRoute)">Go to Activity</Button>
    </div>
    <ErrorState
      v-else-if="error !== null && answer === null"
      :error="error"
      :at="record.errorUpdatedAt.value || null"
      :busy="record.isFetching.value"
      @retry="void record.refetch()"
    />
    <div v-else-if="answer === null" role="status" class="text-muted-foreground text-sm">
      {{ loading.shown.value ? (loading.slow.value ? 'Still working…' : 'Loading the change…') : '' }}
    </div>
    <template v-else>
      <div class="flex flex-wrap items-center gap-2">
        <Button
          v-if="canMark"
          variant="outline"
          size="sm"
          aria-label="Looks right"
          :aria-keyshortcuts="ariaKeys(K.looks_right, port.apple)"
          :aria-disabled="mark.busy.value ? 'true' : undefined"
          class="aria-disabled:opacity-50"
          @click="looksRight"
        >
          Looks right <span class="text-muted-foreground text-xs">{{ keysText(K.looks_right, port.apple) }}</span>
        </Button>
        <Button
          variant="outline"
          size="sm"
          aria-label="Next not reviewed"
          :aria-keyshortcuts="ariaKeys(K.next_not_reviewed, port.apple)"
          @click="nextOne"
        >
          Next not reviewed
          <span class="text-muted-foreground text-xs">{{ keysText(K.next_not_reviewed, port.apple) }}</span>
        </Button>
        <Button v-if="transactionsTo !== null && shownTransactions !== null" variant="outline" size="sm" as-child>
          <RouterLink
            id="ft-change-transactions"
            :to="transactionsTo"
            tabindex="0"
            @click="drill.open($event, 'ft-change-transactions', transactionsTo)"
            >{{ shownTransactions.label }}</RouterLink
          >
        </Button>
        <Button variant="outline" size="sm" @click="copyLink">Copy link</Button>
        <Button
          variant="outline"
          size="sm"
          aria-label="Undo"
          :aria-keyshortcuts="ariaKeys(K.undo, port.apple)"
          :aria-disabled="undoBlocked !== null ? 'true' : undefined"
          :aria-describedby="undoBlocked !== null ? 'ft-undo-why' : undefined"
          class="aria-disabled:opacity-50"
          @click="undo"
        >
          Undo <span class="text-muted-foreground text-xs">{{ keysText(K.undo, port.apple) }}</span>
        </Button>
      </div>
      <p v-if="undoBlocked !== null" id="ft-undo-why" class="text-muted-foreground text-sm">{{ undoBlocked }}</p>
      <p v-if="listFailed" class="text-muted-foreground text-sm">
        Could not read the activity list, so Next not reviewed waits. {{ STALE_TEXT }}
        <Button variant="link" size="sm" class="px-1" @click="void list.refetch()">Try again</Button>
      </p>

      <dl class="bg-card shadow-card grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-xl p-4 text-sm">
        <template v-if="who !== null">
          <dt class="text-muted-foreground">Who</dt>
          <dd class="[overflow-wrap:anywhere]">
            <WhoText v-bind="who.who" /><span v-if="who.note !== null" class="text-muted-foreground">
              · {{ who.note }}</span
            >
          </dd>
        </template>
        <template v-if="when !== null">
          <dt class="text-muted-foreground">When</dt>
          <dd>{{ when }}</dd>
        </template>
        <dt class="text-muted-foreground">Status</dt>
        <dd class="flex flex-col gap-1">
          <span>
            {{ status?.text }}
            <span
              v-if="pill !== null"
              class="bg-chip text-chip-foreground ml-1 rounded-full px-2 py-0.5 text-xs font-semibold"
              >{{ pill.text }}</span
            >
          </span>
          <span v-if="status?.line" class="[overflow-wrap:anywhere]">{{ status.line }}</span>
          <RouterLink
            v-if="status?.checkLedger && transactionsTo !== null"
            id="ft-change-check"
            :to="transactionsTo"
            tabindex="0"
            class="text-primary underline underline-offset-2"
            @click="drill.open($event, 'ft-change-check', transactionsTo)"
            >Check the ledger: show these transactions</RouterLink
          >
          <span v-if="change === null && !answer.newer" class="text-muted-foreground">
            Finzytrack cannot read this change’s record, so its details are not shown.
          </span>
          <span v-if="undoneLine !== null" class="flex flex-wrap gap-x-2">
            {{ undoneLine.text }}
            <RouterLink
              v-if="undoneLine.by !== null"
              :to="changeRoute(ws, undoneLine.by)"
              tabindex="0"
              class="text-primary underline underline-offset-2"
              >Open the undo</RouterLink
            >
          </span>
          <span
            v-if="change !== null && change.undoes !== null && change.undoes.length > 0"
            class="flex flex-wrap gap-x-2"
          >
            This change is an undo.
            <RouterLink
              v-for="u in change.undoes"
              :key="u"
              :to="changeRoute(ws, u)"
              tabindex="0"
              class="text-primary underline underline-offset-2"
              >Open the change it undid</RouterLink
            >
          </span>
        </dd>
        <template v-if="change?.reason">
          <dt class="text-muted-foreground">Why</dt>
          <dd class="flex flex-col gap-1">
            <blockquote class="bg-muted rounded-md px-3 py-2 [overflow-wrap:anywhere]">{{ change.reason }}</blockquote>
            <span v-if="agent" class="text-muted-foreground">The agent’s own words.</span>
          </dd>
        </template>
      </dl>
      <p v-if="agent" class="text-muted-foreground text-sm">{{ AI_LINE }}</p>

      <ChangeView v-if="change !== null" :change="change" :outcome="viewOutcome" :read-key="changeId" />
      <p
        v-if="change !== null && change.files.length > 0"
        class="text-muted-foreground text-sm [overflow-wrap:anywhere]"
      >
        Files:
        {{
          change.files
            .map((f) => (changedOutside.has(f.path) ? `${f.path} (changed outside Finzytrack since)` : f.path))
            .join(', ')
        }}
      </p>
    </template>
  </div>
</template>
