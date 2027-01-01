<script setup lang="ts">
// The Transactions page, reading (S1045, A-transactions TS11; Part A "Screens and flows", boards 1, 2, 4, 9; B.2.6
// `features/transactions/`): every transaction the filters select, newest first, from `transactions.list` a page at a
// time (`useCursorPages`), with the footer's exact totals from `transactions.totals` over the whole filter.
// - **Filters** (FilterBar, live after its pause, in the URL: `domain/transactionFilters.ts`, CAP-TXN-DEEPLINK): the
//   period control (no period in the link: Last 90 days, R2-D36), the search (payee, narration, memo, metadata, and
//   amounts, account names, tags and links: R2-D9; never identity keys: B-J31), the account field (the account and its
//   sub-accounts), "+ Filter" (amount, currency, flag, tag, link, account type, documents, metadata, unbalanced).
// - **The grid** (DataTable, row mode while nothing edits; `columns.ts`): one row per posting, the Memo fallback (B-J18),
//   the column menu and density per workspace (table id `transactions`), sorting by Date, Payee or Amount on the
//   server; while sorted by Amount a line above the table says how, and describes the Amount header (R2-D20, R2-D26:
//   on screen, never a hover-only tip); a first press on Amount sorts largest first (board 2).
// - **Selection** (Space, ⇧↑↓, ⌘A, the checkboxes; R2-D5): a bar above the table says "40 selected (12 not on screen)"
//   and offers "Select all N matching" (the whole filter, S.7; focus stays on it), Copy (⌘C's button, R2-D19) and
//   Clear selection (Esc; focus back to the table's row). A new filter clears the selection (the table says so). When
//   the ledger changes and the held pages are read again, a selected transaction no longer among them (deleted or
//   rewritten) is let go (fix round 1, V1; the table says so).
// - **States** (board 9; QueryState's table mode): loading, empty with "Clear filters", a failed re-read with the rows
//   kept; the footer reads on its own ("Totals · computing…", or its own failure with Try again).
// - **S1046 (TS12): the status of every row by keyboard.** The Status column (`StatusCell`, `status.ts`; problems first,
//   A-J21; "Unbalanced" in words, A-J17), its words on the focused row (R2-D26), and a legend line under the footer
//   (board 1) naming the kinds. **⌥U** (R2-T24) moves focus to the next unbalanced transaction in the list's order;
//   past the loaded rows it reads the next pages ("Searching… Esc stops", with Stop) and says "No more unbalanced
//   transactions below." only when the server answered that no page is left for the same read; a failed page, a page
//   that adds no rows, a new filter or a ledger change stop it and say so. **⌥H**, and the row's ⋯ menu (Shift+F10, a
//   right-click), open Activity on the transaction (Activity's `entry` filter by its key digest, `useShowInActivity`);
//   a transaction with no key digest (a pad's, or two at one place) says it has none. Back from Activity returns focus
//   to the row. The footer reads in plain words and its "N unbalanced" adds the "Unbalanced only" chip (R2-D35);
//   amounts are neutral (R2-D42, J-D8). Only a settled filter or sort change makes a Back step (R2-D31, `useFilters`): ⌥U, the ⋯ menu,
//   selecting, moving and the column menu never touch the URL.
// - **S1066 (TS18), S1067 (TS19a): the kept draft and editing** (`usePageDraft`, `draft/useDraftSave.ts`): the grid in
//   cell mode, each kept edit a step; the bottom bar (`SaveBar`), ⌘S from anywhere (an open cell's edit kept first,
//   R2-T8), the "Last save" line (A-J28); ⌘⌫, ⌥K, ⌥A, the ⋯'s Remove posting, ⌘Z, Show changes, hidden draft rows (R2-D8).
// Not yet: New transaction (TS19c, BL-1191); changed elsewhere (TS20); the bulk actions (TS21); the details panel (TS24); the
// statuses the page has no facts for yet (reconciled, a category's confidence: TS34, TS36).
import { CircleDot, Paperclip, TriangleAlert } from '@lucide/vue'
import { useQuery } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { readAnswerQuery, useApi } from '../../api/client'
import type { ReadParams } from '../../api/keys'
import { queryLimitsOf } from '../../api/limits'
import { useCursorPages } from '../../api/pages'
import { accountKinds, useAccounts } from '../../catalog/accounts'
import EmptyState from '../../components/app/EmptyState.vue'
import AccountFilter from '../../components/app/filters/AccountFilter.vue'
import FilterBar from '../../components/app/filters/FilterBar.vue'
import { useFilters } from '../../components/app/filters/useFilters'
import { KEYS } from '../../components/app/keyActions'
import { ariaKeys, chordOf, keysText, pageKey } from '../../components/app/keyGroups'
import QueryState from '../../components/app/QueryState.vue'
import { useRecordReturnFocus, useReturnFocus } from '../../components/app/returnFocus'
import DataTable from '../../components/app/table/DataTable.vue'
import { emptySelection, type Selection } from '../../components/app/table/selection'
import { useTablePort } from '../../components/app/table/tablePort'
import TotalsFooter from '../../components/app/table/TotalsFooter.vue'
import type { PageKey, RowMenuItem, TableSort } from '../../components/app/table/types'
import { parseCivilDate } from '../../domain/brands'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import { useQueryState } from '../../components/app/useQueryState'
import { showToast } from '../../components/app/useToasts'
import { Button } from '../../components/ui/button'
import { Kbd } from '../../components/ui/kbd'
import { TRANSACTION_FILTERS } from '../../domain/transactionFilters'
import { SORT_HELP_ID, type TxnRow } from './columns'
import { STATUS_KINDS } from './status'
import { activityLinkOf, NO_KEY, rowLabelOf } from './showActivity'
import { useNextUnbalanced } from './useNextUnbalanced'
import { blockId, selectionLine, sortWords } from './view'
import AddLineDialog from './AddLineDialog.vue'
import { fieldsOf } from './rows'
import { usePageDraft } from './usePageDraft'
import SaveBar from '../../components/app/SaveBar.vue'
import { changeRoute } from '../../components/app/change/changeLink'
import { ProposalReview } from '../changes'

const LIST = '/api/w/{ws}/ops/transactions.list' as const
const TOTALS = '/api/w/{ws}/ops/transactions.totals' as const
const NOUN = { one: 'transaction', other: 'transactions' } as const

const route = useRoute()
const router = useRouter()
const api = useApi()
const port = useTablePort()
const ws = String(route.params['ws'] ?? '')

// the totals' limits are the filter inputs' (the list takes the same, plus the sort)
const filters = useFilters(TRANSACTION_FILTERS, { limits: queryLimitsOf(TOTALS) })
const accounts = useAccounts(ws)
// "+ Filter"'s "Account type": the kinds the ledger's accounts have (ADR-0024: never a root list of ours)
const choices = computed(() => ({
  accountType: accountKinds(accounts.data.value ?? []).map((k) => ({ value: k, label: k })),
}))
const sort = computed((): TableSort => filters.applied.value.sort)
const account = computed(() => filters.applied.value.account ?? null)
const listParams = computed((): ReadParams<typeof LIST> => ({
  path: { ws },
  query: { ...filters.input.value, ...filters.view.value },
}))
const totalsParams = computed((): ReadParams<typeof TOTALS> => ({ path: { ws }, query: filters.input.value }))
const readKey = computed(() => JSON.stringify(listParams.value.query))

const pages = useCursorPages(api, LIST, listParams, { key: blockId })
const state = useQueryState(pages.query, { isEmpty: (rows) => rows.length === 0 })
const totals = useQuery(
  computed(() => ({ ...readAnswerQuery(api, TOTALS, totalsParams.value), meta: { errors: 'state' as const } })),
)
const pageRoot = useTemplateRef<HTMLElement>('pageRoot')
const pd = usePageDraft(ws, {
  root: pageRoot,
  filters: computed(() => filters.input.value),
  readKey,
  listed: computed(() => pages.items.value),
  ledgerVersion: pages.ledgerVersion,
  accounts: computed(() => accounts.data.value),
  table: () => table.value,
})
const { draftSave, showChanges, draftOnly, items, blocks, addLine, addOpen } = pd
const sortLine = computed(() => sortWords(sort.value, filters.applied.value))

// --- Selection (R2-D5, S.7) ----------------------------------------------------------------------------------------
const selection = shallowRef<Selection>(emptySelection(readKey.value))
const line = computed(() =>
  selectionLine(
    selection.value,
    blocks.value.map((b) => b.id),
    pages.total.value,
  ),
)
const COPY = { text: keysText(KEYS.table.copy, port.apple), aria: ariaKeys(KEYS.table.copy, port.apple) }
const CLEAR = { text: keysText(KEYS.table.clear, port.apple), aria: ariaKeys(KEYS.table.clear, port.apple) }

// --- Keys and focus --------------------------------------------------------------------------------------------------
const bar = useTemplateRef<{ focusText(): void }>('bar')
const table = useTemplateRef<{
  activeCell(): HTMLElement | null
  activeLine(): number | null
  activeId(): string | null
  activateBlock(id: string): Promise<boolean>
  selectAll(): void
  clearSelection(): void
  copy(): Promise<void>
  keepLoaded(loaded: readonly string[]): void
}>('table')
// A new generation of every held page (the ledger changed, the pages were read again; a mixed moment between is
// null and skipped): selected transactions no longer among them are let go (V1). A new filter's read clears the
// selection by its read key already.
let heldAt: string | null = null
watch(pages.ledgerVersion, (now) => {
  if (now === null) return
  if (heldAt !== null && now !== heldAt) table.value?.keepLoaded(blocks.value.map((b) => b.id))
  heldAt = now
})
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
function onSort(s: TableSort): void {
  filters.set({ sort: { key: s.key as 'date' | 'amount' | 'payee', direction: s.direction } })
}
function selectAll(): void {
  if (!line.value.allSelected) table.value?.selectAll()
}
function clearSelection(): void {
  table.value?.clearSelection()
  toTable()
}

// --- ⌥U, the next unbalanced transaction (R2-T24) --------------------------------------------------------------------
const next = useNextUnbalanced({
  blocks,
  paging: pages.paging,
  readKey,
  ledgerVersion: pages.ledgerVersion,
  activate: async (id) => (await table.value?.activateBlock(id)) ?? false,
})
onBeforeUnmount(next.stop)

// --- Show Activity (⌥H, the ⋯ menu; Part A "Show Activity", D13) ---------------------------------------------------
const recordReturn = useRecordReturnFocus()
const RETURN_PREFIX = 'transactions-row:'
function showActivity(row: TxnRow): void {
  const to = activityLinkOf(ws, row.item)
  if (to === null) {
    showToast({ tone: 'info', title: NO_KEY })
    return
  }
  recordReturn(`${RETURN_PREFIX}${blockId(row.item)}`)
  void router.push(to)
}
const heading = useTemplateRef<HTMLElement>('heading')
useReturnFocus({
  ready: () => state.kind.value === 'data',
  heading: () => heading.value,
  focus: async (id) =>
    id.startsWith(RETURN_PREFIX)
      ? ((await table.value?.activateBlock(id.slice(RETURN_PREFIX.length))) ?? false)
      : false,
})
const rowMenu = (row: TxnRow): readonly RowMenuItem[] => {
  const keyless = row.item.key_digest === null
  return [
    ...pd.menuItems(row),
    {
      label: 'Show Activity',
      keys: chordOf(KEYS.transactions.activity),
      disabled: keyless,
      ...(keyless ? { note: NO_KEY } : {}),
      run: () => {
        showActivity(row)
      },
    },
  ]
}
/** The page's keys (the key registry's `KEYS.transactions`): ⌥U, ⌥H. */
const keys: readonly PageKey<TxnRow>[] = [
  pageKey(KEYS.transactions.next_unbalanced, ({ block }: { block: TxnRow | null }) => {
    void next.run(block === null ? null : blockId(block.item))
  }),
  pageKey(KEYS.transactions.activity, ({ block }: { block: TxnRow | null }) => {
    if (block !== null) showActivity(block)
  }),
  ...pd.keys,
]
const ESC_STOPS = keysText(KEYS.table.clear, port.apple)
/** Esc while ⌥U searches (R2-T24, "Esc stops"): the table asks the page first (`escapeFirst`), so Esc stops the
 * search and does not also clear the selection; at any other time Esc is the table's. */
function escapeFirst(): boolean {
  if (!next.searching.value) return false
  next.stop()
  return true
}
/** The page title's attributes (a focus target of its own: Back's return focus, when the row is gone). */
const HEADING = {
  tabindex: -1,
  class: 'text-page-title tracking-title font-bold focus-visible:outline-2',
} as const
const LEGEND = STATUS_KINDS
/** Board 1's hint at the legend line's end (verifier F6): what is built of it. Its "Enter edit" and "o details" come
 * with editing (TS15) and the details panel (TS24, ⌥O since S0237). */
const HELP_KEYS = keysText(KEYS.shell.help, port.apple)

/** R2-T8, R2-D1: ⌘S and ⌘↵ in an open cell keep its edit, then save. */
const CELL_SAVE = [KEYS.transactions.save, KEYS.review.confirm] as const
</script>

<template>
  <div ref="pageRoot" class="flex min-h-0 flex-1 flex-col gap-3">
    <div>
      <div class="flex items-baseline gap-3">
        <h1 ref="heading" v-bind="HEADING">Transactions</h1>
        <UpdatingNote :updating="state.updating.value" />
      </div>
      <p class="text-muted-foreground mt-0.5">Find, check and edit the transactions in this workspace.</p>
    </div>
    <FilterBar
      ref="bar"
      :filters="filters"
      :choices="choices"
      label="Filter transactions"
      search-label="Search payee, narration, account, amount, tags, links, memo and metadata"
      search-placeholder="Payee, account, amount, tag, memo…"
      @submit="toTable"
    >
      <template #account="{ focusChip }">
        <AccountFilter :filters="filters" :ws="ws" :focus-chip="focusChip" />
      </template>
    </FilterBar>
    <!-- The selection line (board 4's, without the bulk actions, which come with TS21): Tab reaches it before the table -->
    <div
      v-if="line.text !== null"
      role="group"
      aria-label="Selection"
      class="bg-card shadow-card flex flex-wrap items-center gap-3 rounded-lg px-3.5 py-2 text-sm"
    >
      <p role="status" class="font-medium">{{ line.text }}</p>
      <Button
        v-if="line.selectAll !== null"
        variant="outline"
        size="sm"
        :aria-disabled="line.allSelected ? 'true' : undefined"
        class="aria-disabled:opacity-50"
        @click="selectAll"
      >
        {{ line.selectAll }}
      </Button>
      <Button variant="outline" size="sm" :aria-keyshortcuts="COPY.aria" @click="() => void table?.copy()">
        Copy <span class="text-muted-foreground text-xs">{{ COPY.text }}</span>
      </Button>
      <Button variant="ghost" size="sm" :aria-keyshortcuts="CLEAR.aria" @click="clearSelection">
        Clear selection <span class="text-muted-foreground text-xs">{{ CLEAR.text }}</span>
      </Button>
    </div>
    <!-- A-J28: the last save, kept until the next save or until the page is left -->
    <p v-if="draftSave.lastSave.value !== null" role="status" class="text-sm">
      {{ draftSave.lastSave.value.text }}
      <RouterLink :to="changeRoute(ws, draftSave.lastSave.value.changeId)" class="underline underline-offset-2">
        Show Activity
      </RouterLink>
    </p>
    <p v-if="sortLine !== null" :id="SORT_HELP_ID" class="text-muted-foreground text-sm">{{ sortLine }}</p>
    <!-- R2-D8: Show draft only, until it is pressed again -->
    <p v-if="draftOnly" role="status" class="text-sm">Showing only the transactions in your draft.</p>
    <!-- ⌥U past the loaded rows (R2-T24): what it does now, Esc's visible button; then how it stopped, if it did -->
    <div class="flex items-center gap-3 text-sm empty:hidden">
      <template v-if="next.searching.value">
        <p role="status" class="text-muted-foreground">Searching… {{ ESC_STOPS }} stops</p>
        <Button variant="outline" size="sm" @click="next.stop">Stop</Button>
      </template>
      <p v-else-if="next.said.value !== ''" role="status" class="text-muted-foreground">{{ next.said.value }}</p>
    </div>
    <!-- at least 18rem for the table: on a phone the wrapped filter bar would otherwise squeeze it to nothing -->
    <QueryState :state="state" noun="transactions" :columns="pd.columns.length" table class="min-h-72 flex-1">
      <template #table>
        <DataTable
          ref="table"
          class="min-h-72 flex-1"
          label="Transactions"
          :columns="pd.columns"
          :blocks="blocks"
          :total="draftOnly ? items.length : pages.total.value"
          :noun="NOUN"
          :read-key="readKey"
          :state="state"
          :paging="draftOnly ? null : pages.paging.value"
          table-id="transactions"
          density-toggle
          selectable
          grid-lines="ledger"
          :sort="sort"
          :on-sort="onSort"
          :focus-filter="focusFilter"
          :keys="keys"
          :escape-first="escapeFirst"
          :row-menu="rowMenu"
          :row-label="(r: TxnRow) => rowLabelOf(r.item)"
          :on-save="draftSave.save"
          :remap-focus="draftSave.remap"
          :save-actions="CELL_SAVE"
          mode="cell"
          :on-commit="pd.onCommit"
          :read-only="pd.readOnly"
          @selection-change="(s) => (selection = s)"
        >
          <template #empty>
            <EmptyState
              title="No transactions match these filters."
              body="Clear a filter or choose a longer period."
              action="Clear filters"
              @action="clearFilters"
            />
          </template>
        </DataTable>
      </template>
    </QueryState>
    <TotalsFooter
      :totals="
        totals.data.value === undefined
          ? undefined
          : { data: totals.data.value.data, ledgerVersion: totals.data.value.meta.ledger_version }
      "
      :failed="totals.isError.value"
      :retrying="totals.isFetching.value"
      :rows-version="pages.ledgerVersion.value"
      :account="account"
      :on-unbalanced="() => filters.set({ unbalanced: true })"
      @retry="totals.refetch()"
    />
    <!-- board 1's legend line: what each status icon means, so nothing is told only by an icon's hover (R2-D26);
         at its end the board's hint: what stays put, and the key list's keys -->
    <div class="text-muted-foreground flex flex-wrap items-center gap-x-3.5 gap-y-1 text-xs">
      <p role="note" aria-label="What the status icons mean" class="flex flex-wrap items-center gap-x-3.5">
        <span>Status column, problems first:</span>
        <span v-for="k in LEGEND" :key="k.kind" class="inline-flex items-center gap-1">
          <TriangleAlert v-if="k.kind === 'unbalanced'" aria-hidden="true" class="text-destructive size-3.25" />
          <b v-else-if="k.kind === 'pending'" aria-hidden="true">!</b>
          <CircleDot v-else-if="k.kind === 'changed'" aria-hidden="true" class="text-primary size-3.25" />
          <Paperclip v-else aria-hidden="true" class="size-3.25" />
          {{ k.legend }}
        </span>
      </p>
      <p class="ml-auto">
        Checkbox, Status and # stay put when you scroll sideways · <Kbd>{{ HELP_KEYS }}</Kbd> all keys
      </p>
    </div>
    <!-- Δ1: pinned to the window's bottom while the draft has steps (R2-D14: toasts stack above it) -->
    <SaveBar
      v-if="draftSave.bar.value !== null"
      v-bind="draftSave.bar.value"
      :notice="pd.notice.value"
      @save="draftSave.save"
      @review="draftSave.review"
      @discard="() => void draftSave.discard()"
      @undo="draftSave.undoStep"
      @toggle-changes="showChanges = !showChanges"
      @toggle-draft-only="draftOnly = !draftOnly"
    />
    <AddLineDialog
      v-if="addLine !== null"
      v-model:open="addOpen"
      :ws="ws"
      :row-label="rowLabelOf(addLine.row.item)"
      :open-on="parseCivilDate(fieldsOf(addLine.row).date) ?? undefined"
      :currency="addLine.currency"
      :refused="pd.addRefused.value"
      @add="pd.onAddLine"
    />
    <ProposalReview :flow="draftSave.flow" />
  </div>
</template>
