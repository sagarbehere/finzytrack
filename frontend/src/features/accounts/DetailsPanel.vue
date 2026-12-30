<script setup lang="ts">
// The details panel (S2007, A-accounts UI1c; A-accounts.md Part A §1 "The details panel", board 2): one account in
// sections, each a heading and a two-column list of muted labels and their values, space between sections (MR11). It
// is read only: what it shows is `details.ts`' words over the page's reads (the figure, the marks, the accounts) and
// its own (`reads.ts`: the account, the vocabulary, the span). The actions a write needs (Add balance check…, the
// pencils' Edit…, Add note…, Attach file…, Reconcile…) are drawn disabled with one short reason until their slices
// (UI2a, UI2b, UI4a); per item ⋯ menus, a reconciliation left open, "Broken by", "from Reconcile" and the budget wait
// for their reads (B.10 UI1c's row, S2007 Decisions).
// Keys (INV-33): Esc in the panel gives focus back to the row; ⌥O closes it.
import { Pencil, X } from '@lucide/vue'
import { computed, ref, useId, useTemplateRef, watch } from 'vue'

import type { AccountBalance, AccountItem, AccountMark } from '../../api/schemas'
import type { CivilDate } from '../../domain/brands'
import IconButton from '../../components/app/IconButton.vue'
import { KEYS } from '../../components/app/keyActions'
import { pressIs } from '../../components/app/keyGroups'
import { useTablePort } from '../../components/app/table/tablePort'
import { Button } from '../../components/ui/button'
import {
  balanceSection,
  checkLines,
  detailsSection,
  documentWords,
  headerLine,
  reconSection,
  SHOWN_ITEMS,
  showAllWords,
  spanLine,
  type DetailsFacts,
  type ReadState,
} from './details'
import { useAccountDetail, useSpan, useVocabulary } from './reads'

const props = defineProps<{
  ws: string
  name: string
  item: AccountItem | undefined
  figure: AccountBalance | null
  /** Where the figures' read stands (S2007 fix round 1, V1): only a read figure is worded. */
  figuresState: ReadState
  /** The account's basis from an earlier read, for the heading while this figure is unread (round 2, V9). */
  basis: 'balance' | 'period' | null
  mark: AccountMark | undefined
  /** Where the marks' read stands (V2). */
  marksState: ReadState
  facts: DetailsFacts
  /** Show Transactions' filters for the row, as the operation's input, and their dates (the count's words). */
  span: { input: Record<string, unknown>; from: CivilDate | null; to: CivilDate } | null
}>()
const emit = defineEmits<{
  close: []
  back: []
  showClosed: []
  showTransactions: []
  showActivity: []
  retryFigures: []
  retryMarks: []
}>()

const detail = useAccountDetail(props.ws, () => props.name)
const vocabulary = useVocabulary(props.ws, () => detail.data.value?.open != null)
const counted = useSpan(props.ws, () => props.span?.input ?? null)

/** The answer for the account on show: a newer account's read never shows the older one's answer. */
const d = computed(() => {
  const v = detail.data.value
  return v !== undefined && v.name === props.name ? v : null
})
const header = computed(() => (d.value === null ? null : headerLine(d.value)))
const balance = computed(() => balanceSection(props.name, props.figure, props.facts, props.basis))
const spanWords = computed(() => {
  const s = counted.span.value
  const scope = props.span
  return s === null || scope === null ? null : spanLine(s, scope.from, scope.to)
})
const recon = computed(() => reconSection(props.item, props.mark, props.facts, props.marksState))
const checks = computed(() => (d.value === null ? null : checkLines(d.value.checks.items, props.facts)))
const details = computed(() => (d.value === null ? null : detailsSection(d.value, vocabulary.data.value ?? null)))
const reconciledKind = computed(() => props.item?.reconciled_kind === true)

/** "Show all N" per list, opened in place; a new account closes them. */
const all = ref({ checks: false, notes: false, documents: false })
watch(
  () => props.name,
  () => {
    all.value = { checks: false, notes: false, documents: false }
  },
)
function shown<T>(items: readonly T[], open: boolean): readonly T[] {
  return open ? items : items.slice(0, SHOWN_ITEMS)
}

// the panel's own keys (a part's keys are a template `@keydown`; the shell claims Esc before any page key): Esc gives
// focus back to the row, ⌥O closes the panel
const port = useTablePort()
function onKey(e: KeyboardEvent): void {
  if (pressIs(KEYS.accounts.details, e, port.apple)) {
    e.preventDefault()
    emit('close')
  } else if (pressIs(KEYS.layer.close, e, port.apple)) {
    e.preventDefault()
    emit('back')
  }
}

// Show closed accounts removes its own button (the closed money becomes rows): focus stays in the panel (V4)
const root = useTemplateRef<HTMLElement>('root')
function showClosed(): void {
  root.value?.focus()
  emit('showClosed')
}

const titleId = useId()
const NOT_YET = 'Not available yet.'
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- the keys of the controls inside it -->
  <section
    ref="root"
    tabindex="-1"
    :aria-labelledby="titleId"
    class="bg-card shadow-card flex max-h-full min-h-0 w-full flex-col overflow-y-auto rounded-xl text-sm lg:w-[28rem] lg:shrink-0 focus-visible:outline-2"
    @keydown="onKey"
  >
    <div class="flex items-start justify-between gap-2 border-b px-5 pt-4 pb-3">
      <div class="min-w-0">
        <h2 :id="titleId" class="font-semibold break-all">{{ props.name }}</h2>
        <p v-if="header !== null" class="text-muted-foreground mt-0.5">{{ header }}</p>
      </div>
      <IconButton label="Close the details panel" size="icon-sm" @click="emit('close')">
        <X aria-hidden="true" />
      </IconButton>
    </div>

    <!-- Balance (MR2-7, MR2-10, MR3-9, D10) -->
    <div class="border-b px-5 py-4">
      <h3 class="text-muted-foreground mb-2 text-xs font-semibold tracking-wide uppercase">{{ balance.heading }}</h3>
      <p v-if="props.figuresState === 'reading'" class="text-muted-foreground">Reading the balances…</p>
      <p v-else-if="props.figuresState === 'failed'" role="status" class="flex items-center gap-3">
        Could not read the balances.
        <Button variant="outline" size="sm" @click="emit('retryFigures')">Try again</Button>
      </p>
      <dl v-else class="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
        <template v-for="(r, i) in balance.rows" :key="i">
          <dt class="text-muted-foreground">{{ r.label }}</dt>
          <dd class="tabular-nums" :class="r.tone === 'muted' ? 'text-muted-foreground' : ''">{{ r.value }}</dd>
        </template>
      </dl>
      <template v-if="props.figuresState === 'read'">
        <p v-for="(line, i) in balance.includes" :key="i" class="mt-1">{{ line }}</p>
      </template>
      <Button
        v-if="props.figuresState === 'read' && balance.closed"
        variant="link"
        size="sm"
        class="h-auto px-0"
        @click="showClosed"
      >
        Show closed accounts
      </Button>
      <p v-if="spanWords !== null" class="text-muted-foreground mt-1">{{ spanWords }}</p>
      <p v-else-if="counted.error.value !== null" class="text-muted-foreground mt-1">
        Could not count the transactions.
      </p>
    </div>

    <!-- Reconciliation (UX-D14, UX-D8, MR3-7, MR4-3) -->
    <div v-if="recon !== null" class="border-b px-5 py-4">
      <h3 class="text-muted-foreground mb-2 text-xs font-semibold tracking-wide uppercase">{{ recon.heading }}</h3>
      <p v-if="recon.status !== null" :role="recon.failed ? 'status' : undefined" class="flex items-center gap-3">
        <span :class="recon.failed ? '' : 'text-muted-foreground'">{{ recon.status }}</span>
        <Button v-if="recon.failed" variant="outline" size="sm" @click="emit('retryMarks')">Try again</Button>
      </p>
      <div
        v-for="(e, i) in recon.entries"
        :key="i"
        class="mt-2 first:mt-0"
        :class="e.state === 'fails' ? 'border-destructive border-l-2 pl-3' : ''"
      >
        <p :class="e.state === 'fails' ? 'text-destructive font-medium' : ''">
          <span aria-hidden="true">{{ e.state === 'fails' ? '✕ ' : e.state === 'reconciled' ? '✓ ' : '○ ' }}</span
          >{{ e.title }}
        </p>
        <dl v-if="e.rows.length > 0" class="mt-1 grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
          <template v-for="(r, j) in e.rows" :key="j">
            <dt class="text-muted-foreground">{{ r.label }}</dt>
            <dd class="tabular-nums" :class="r.tone === 'fails' ? 'text-destructive' : ''">{{ r.value }}</dd>
          </template>
        </dl>
        <p v-for="(n, j) in e.notes" :key="j" class="mt-1">{{ n }}</p>
        <p v-if="e.difference" class="mt-1 flex flex-wrap items-center gap-x-2">
          <Button variant="link" size="sm" class="h-auto px-0" disabled>Find the difference: Reconcile…</Button>
          <span class="text-muted-foreground">{{ NOT_YET }}</span>
        </p>
      </div>
      <p v-for="(p, i) in recon.past" :key="i" class="text-muted-foreground mt-2">{{ p }}</p>
    </div>

    <p v-if="detail.isPending.value && detail.fetchStatus.value !== 'idle'" class="text-muted-foreground px-5 py-4">
      Reading the account…
    </p>
    <p v-else-if="detail.error.value !== null && d === null" role="status" class="flex items-center gap-3 px-5 py-4">
      Could not read this account.
      <Button variant="outline" size="sm" @click="() => void detail.refetch()">Try again</Button>
    </p>

    <template v-if="d !== null">
      <!-- Balance checks (J11, UX-D19, MR2-13) -->
      <div v-if="reconciledKind || d.checks.items.length > 0" class="border-b px-5 py-4">
        <h3 class="text-muted-foreground mb-2 text-xs font-semibold tracking-wide uppercase">{{ checks?.heading }}</h3>
        <ul v-if="checks !== null && checks.lines.length > 0" class="flex flex-col gap-1.5">
          <li v-for="(c, i) in shown(checks.lines, all.checks)" :key="i" class="grid grid-cols-[1fr_auto_auto] gap-x-3">
            <span>
              {{ c.day }}
              <span v-if="c.pad !== null" class="text-muted-foreground block text-xs">{{ c.pad }}</span>
            </span>
            <span class="text-right tabular-nums">{{ c.amount }}</span>
            <span :class="c.failing ? 'text-destructive font-medium' : 'text-muted-foreground'">{{ c.verdict }}</span>
          </li>
        </ul>
        <div class="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <Button
            v-if="!all.checks && (d.checks.items.length > SHOWN_ITEMS || d.checks.next_cursor !== null)"
            variant="link"
            size="sm"
            class="h-auto px-0"
            @click="all.checks = true"
          >
            {{ showAllWords(d.checks.items.length, d.checks.next_cursor !== null) }}
          </Button>
          <span v-if="all.checks && d.checks.next_cursor !== null" class="text-muted-foreground">
            Only the newest {{ d.checks.items.length }} are listed here.
          </span>
          <span class="ml-auto flex items-center gap-2">
            <Button variant="link" size="sm" class="h-auto px-0" disabled>Add balance check…</Button>
            <span class="text-muted-foreground">{{ NOT_YET }}</span>
          </span>
        </div>
      </div>

      <!-- Details (MR13, MR2-11) -->
      <div v-if="details !== null" class="border-b px-5 py-4">
        <div class="mb-2 flex items-center justify-between">
          <h3 class="text-muted-foreground text-xs font-semibold tracking-wide uppercase">Details</h3>
          <IconButton label="Edit Details" size="icon-sm" disabled><Pencil aria-hidden="true" /></IconButton>
        </div>
        <dl class="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
          <template v-for="(r, i) in details.rows" :key="i">
            <dt class="text-muted-foreground">{{ r.label }}</dt>
            <dd class="break-words">{{ r.value }}</dd>
          </template>
        </dl>
        <template v-if="details.investment.length > 0">
          <div class="mt-3 mb-1 flex items-center justify-between">
            <h4 class="font-medium">Investment details</h4>
            <IconButton label="Edit Investment details" size="icon-sm" disabled>
              <Pencil aria-hidden="true" />
            </IconButton>
          </div>
          <dl class="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
            <template v-for="(r, i) in details.investment" :key="i">
              <dt class="text-muted-foreground">{{ r.label }}</dt>
              <dd class="break-words">{{ r.value }}</dd>
            </template>
          </dl>
        </template>
        <div class="mt-3 mb-1 flex items-center justify-between">
          <h4 class="font-medium">Other details</h4>
          <IconButton label="Edit Other details" size="icon-sm" disabled><Pencil aria-hidden="true" /></IconButton>
        </div>
        <dl v-if="details.other.length > 0" class="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1">
          <template v-for="(r, i) in details.other" :key="i">
            <dt class="text-muted-foreground break-all">{{ r.label }}</dt>
            <dd class="break-words">{{ r.value }}</dd>
          </template>
        </dl>
        <p v-else class="text-muted-foreground">No other details.</p>
        <p class="text-muted-foreground mt-2">Editing is not available yet.</p>
      </div>

      <!-- Notes (IC9) -->
      <div class="border-b px-5 py-4">
        <h3 class="text-muted-foreground mb-2 text-xs font-semibold tracking-wide uppercase">Notes</h3>
        <dl v-if="d.notes.items.length > 0" class="grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-4 gap-y-1">
          <template v-for="(n, i) in shown(d.notes.items, all.notes)" :key="i">
            <dt class="text-muted-foreground tabular-nums">{{ n.date }}</dt>
            <dd class="break-words whitespace-pre-line">{{ n.comment }}</dd>
          </template>
        </dl>
        <div class="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <Button
            v-if="!all.notes && (d.notes.items.length > SHOWN_ITEMS || d.notes.next_cursor !== null)"
            variant="link"
            size="sm"
            class="h-auto px-0"
            @click="all.notes = true"
          >
            {{ showAllWords(d.notes.items.length, d.notes.next_cursor !== null) }}
          </Button>
          <span class="ml-auto flex items-center gap-2">
            <Button variant="link" size="sm" class="h-auto px-0" disabled>Add note…</Button>
            <span class="text-muted-foreground">{{ NOT_YET }}</span>
          </span>
        </div>
      </div>

      <!-- Documents -->
      <div class="border-b px-5 py-4">
        <h3 class="text-muted-foreground mb-2 text-xs font-semibold tracking-wide uppercase">Documents</h3>
        <dl v-if="d.documents.items.length > 0" class="grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-4 gap-y-1">
          <template v-for="(doc, i) in shown(d.documents.items, all.documents)" :key="i">
            <dt class="text-muted-foreground tabular-nums">{{ doc.date }}</dt>
            <dd>
              <span class="break-all">{{ documentWords(doc).name }}</span>
              <span v-if="documentWords(doc).source !== null" class="text-muted-foreground">
                · {{ documentWords(doc).source }}
              </span>
            </dd>
          </template>
        </dl>
        <div class="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <Button
            v-if="!all.documents && (d.documents.items.length > SHOWN_ITEMS || d.documents.next_cursor !== null)"
            variant="link"
            size="sm"
            class="h-auto px-0"
            @click="all.documents = true"
          >
            {{ showAllWords(d.documents.items.length, d.documents.next_cursor !== null) }}
          </Button>
          <span class="ml-auto flex items-center gap-2">
            <Button variant="link" size="sm" class="h-auto px-0" disabled>Attach file…</Button>
            <span class="text-muted-foreground">{{ NOT_YET }}</span>
          </span>
        </div>
      </div>
    </template>

    <!-- Links (MR8) -->
    <p class="flex items-center gap-1.5 px-5 py-4">
      <Button variant="link" size="sm" class="h-auto px-0" @click="emit('showTransactions')">Show Transactions</Button>
      <span aria-hidden="true" class="text-muted-foreground">·</span>
      <Button variant="link" size="sm" class="h-auto px-0" @click="emit('showActivity')">Show Activity</Button>
    </p>
  </section>
</template>
