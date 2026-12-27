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
// Not yet: the Status column, ⌥U, ⌥H, neutral amounts and the plainer footer (TS12); editing and the draft (TS14-TS20);
// the bulk actions (TS21); the details panel (TS24).
import { useQuery } from '@tanstack/vue-query'
import { computed, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'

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
import { ariaKeys, keysText } from '../../components/app/keyGroups'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import { emptySelection, type Selection } from '../../components/app/table/selection'
import { useTablePort } from '../../components/app/table/tablePort'
import TotalsFooter from '../../components/app/table/TotalsFooter.vue'
import type { TableSort } from '../../components/app/table/types'
import UpdatingNote from '../../components/app/UpdatingNote.vue'
import { useQueryState } from '../../components/app/useQueryState'
import { Button } from '../../components/ui/button'
import { TRANSACTION_FILTERS } from '../../domain/transactionFilters'
import { SORT_HELP_ID, TRANSACTION_COLUMNS } from './columns'
import { blockId, blockMaker, selectionLine, sortWords } from './view'

const LIST = '/api/w/{ws}/ops/transactions.list' as const
const TOTALS = '/api/w/{ws}/ops/transactions.totals' as const
const NOUN = { one: 'transaction', other: 'transactions' } as const

const route = useRoute()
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
const makeBlocks = blockMaker()
const blocks = computed(() => makeBlocks(pages.items.value ?? []))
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
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <div>
      <div class="flex items-baseline gap-3">
        <h1 tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">Transactions</h1>
        <UpdatingNote :updating="state.updating.value" />
      </div>
      <!-- board 1's line, without "edit" until editing comes (TS15) -->
      <p class="text-muted-foreground mt-0.5">Find and check the transactions in this workspace.</p>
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
    <p v-if="sortLine !== null" :id="SORT_HELP_ID" class="text-muted-foreground text-sm">{{ sortLine }}</p>
    <!-- at least 18rem for the table: on a phone the wrapped filter bar would otherwise squeeze it to nothing -->
    <QueryState :state="state" noun="transactions" :columns="TRANSACTION_COLUMNS.length" table class="min-h-72 flex-1">
      <template #table>
        <DataTable
          ref="table"
          class="min-h-72 flex-1"
          label="Transactions"
          :columns="TRANSACTION_COLUMNS"
          :blocks="blocks"
          :total="pages.total.value"
          :noun="NOUN"
          :read-key="readKey"
          :state="state"
          :paging="pages.paging.value"
          table-id="transactions"
          density-toggle
          selectable
          grid-lines="ledger"
          :sort="sort"
          :on-sort="onSort"
          :focus-filter="focusFilter"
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
      @retry="totals.refetch()"
    />
  </div>
</template>
