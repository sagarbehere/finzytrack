<script setup lang="ts">
// The gallery's paged table page (S0226; A-transactions.md Part B, B.1.3, B.1.4 "Paging", B.1.8, B.1.13): the DataTable
// wired to `transactions.list` through the paging adapter (`api/pages.ts`) and to `transactions.totals` through
// `readAnswerQuery`, with the TotalsFooter, against the invented server (`listServer.ts`, installed as the harness's
// fetch: the real API layer, decoder and QueryClient run), at `/dev/gallery/paged` (`?blocks=N`, default 10,000;
// `?theme=`, `?delay=ms`, `?totals=slow|fail`: the first totals read takes 4 s, "Totals · computing…" while the rows are
// already drawn, P10, or fails, "Could not read the totals." with Try again). Pages of 100 and a bound of 3 pages, so
// pages leave at either end within a short scroll. Buttons: "Change the ledger" (every cursor read before is stale from
// now on: the next page restarts with nothing shown), "Fail the next page" (the next page read fails: "Could not load
// more." with Try again) and "Account filter" (the footer's headline; a new totals read). A re-read of the totals keeps
// the numbers of the same generation on screen while it reads or if it fails (they are still that generation's). Date, Payee and Amount sort on the invented server. Invented data only (INV-23).
// S0227: the FilterBar above the table drives the read through `useFilters` and the Transactions URL contract (in the
// `filters` mode the URL is the address bar's, `/dev/gallery/filters/w/<ws>/transactions?…`); "Last read:" shows the
// list input the invented server last received (the cursor left out), which the e2e compares with the bar; `/` in the
// table reaches the text field, Enter there the table; the empty state's "Clear filters" clears them.
// S0241: the bar's account field (`AccountFilter`) and "+ Filter"'s "Account type" over the accounts catalog
// (`catalog/accounts.ts`), which the invented server answers too (`?accounts=N` more accounts, `fail`, `slow`).
import { useQuery } from '@tanstack/vue-query'
import { computed, inject, shallowRef, useTemplateRef, watch } from 'vue'

import { readAnswerQuery, useApi } from '../../api/client'
import { queryLimitsOf } from '../../api/limits'
import type { ReadParams } from '../../api/keys'
import { useCursorPages } from '../../api/pages'
import { accountKinds, useAccounts } from '../../catalog/accounts'
import EmptyState from '../../components/app/EmptyState.vue'
import AccountFilter from '../../components/app/filters/AccountFilter.vue'
import FilterBar from '../../components/app/filters/FilterBar.vue'
import { useFilters } from '../../components/app/filters/useFilters'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import TotalsFooter from '../../components/app/table/TotalsFooter.vue'
import type { TableBlock, TableSort } from '../../components/app/table/types'
import { useQueryState } from '../../components/app/useQueryState'
import { Button } from '../../components/ui/button'
import { parseMoney } from '../../domain/money'
import { TRANSACTION_FILTERS } from '../../domain/transactionFilters'
import { useErrors } from '../errors'
import { listQuery, totalsQuery } from './filterQuery'
import { FOOTER_ACCOUNT, PAGED_SERVER } from './listServer'
import { COLUMNS, HARNESS_WORKSPACE, type Posting, type Txn } from './tableSpecimen'

const LIST = '/api/w/{ws}/ops/transactions.list' as const
const TOTALS = '/api/w/{ws}/ops/transactions.totals' as const

const server = inject(PAGED_SERVER, null)
// what the app's error path recorded (each would be a toast or the error dialog in the app): the reads here keep their
// errors as state, so this stays 0 (the e2e reads it)
const recorded = useErrors().notices
const api = useApi()

// S0227: the filters, the sort and the drill-down's label come from the URL through the Transactions schema
// the totals' limits are the filter inputs' (the list takes the same, plus the sort)
const filters = useFilters(TRANSACTION_FILTERS, { limits: queryLimitsOf(TOTALS) })
// "+ Filter"'s "Account type": the kinds the ledger's accounts have (ADR-0024: never a root list of ours)
const accounts = useAccounts(HARNESS_WORKSPACE)
const choices = computed(() => ({
  accountType: accountKinds(accounts.data.value ?? []).map((k) => ({ value: k, label: k })),
}))
const sort = computed((): TableSort => filters.applied.value.sort)
const account = computed(() => filters.applied.value.account ?? null)
const listParams = computed((): ReadParams<typeof LIST> => ({
  path: { ws: HARNESS_WORKSPACE },
  query: listQuery(filters),
}))
const totalsParams = computed((): ReadParams<typeof TOTALS> => ({
  path: { ws: HARNESS_WORKSPACE },
  query: totalsQuery(filters),
}))

const pages = useCursorPages(api, LIST, listParams, { key: (b) => `${b.id}\u0000${b.content_hash}`, maxPages: 3 })
type Item = NonNullable<typeof pages.items.value>[number]
/** What the invented server last received for the list (the e2e compares it with the bar), the cursor left out. */
const lastRead = shallowRef('none')
// the server's record is not reactive: read it again whenever the list's rows or their read change
watch([() => pages.items.value, () => pages.query.isFetching.value], () => {
  const read = server?.reads.filter((r) => r.path === 'transactions.list').at(-1)
  if (read === undefined) return
  const query = Object.entries(read.query).filter(([k]) => k !== 'cursor')
  lastRead.value = JSON.stringify(Object.fromEntries(query.sort(([a], [b]) => (a < b ? -1 : 1))))
})
/** The list input of the rows on screen (the read's key, the cursor aside). */
const listInput = computed(() => {
  // JSON leaves out undefined values itself
  const query = Object.entries(listParams.value.query ?? {})
  return JSON.stringify(Object.fromEntries(query.sort(([a], [b]) => (a < b ? -1 : 1))))
})
const state = useQueryState(pages.query, { isEmpty: (rows) => rows.length === 0 })
const totals = useQuery(
  computed(() => ({ ...readAnswerQuery(api, TOTALS, totalsParams.value), meta: { errors: 'state' as const } })),
)

const zero = parseMoney('0')
if (zero === null) throw new TypeError('0 is not Money')
/** A posting with no units (Beancount leaves one only on an error) is drawn as 0 in this specimen. */
const ZERO = zero

// One table block per item, made once per item object (structural sharing keeps an unchanged item's object across a
// refetch, so its block, and its drawn row, are kept too: P3).
const made = new WeakMap<Item, TableBlock<Txn, Posting>>()
function blockOf(item: Item): TableBlock<Txn, Posting> {
  const kept = made.get(item)
  if (kept !== undefined) return kept
  const block: TableBlock<Txn, Posting> = {
    id: `${item.id}\u0000${item.content_hash}`,
    block: {
      n: Number(item.id.slice(1)) + 1,
      date: item.date,
      flag: item.flag ?? '',
      payee: item.payee ?? '',
      narration: item.narration,
      memo: '',
    },
    lines: item.postings.map((p) => ({
      account: p.account,
      amount: p.amount ?? ZERO,
      currency: p.commodity ?? '',
    })),
  }
  made.set(item, block)
  return block
}
const blocks = computed(() => (pages.items.value ?? []).map(blockOf))
const readKey = computed(() => JSON.stringify(listParams.value.query))

function changeLedger(): void {
  server?.changeLedger()
}
function failNext(): void {
  server?.failPages(1)
}
function toggleAccount(): void {
  filters.set({ account: account.value === null ? { name: FOOTER_ACCOUNT, match: 'subtree' } : undefined })
}
function onSort(s: TableSort): void {
  filters.set({ sort: { key: s.key as 'date' | 'amount' | 'payee', direction: s.direction } })
}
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
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Transactions</h1>
    <FilterBar ref="bar" :filters="filters" :choices="choices" @submit="toTable">
      <template #account="{ focusChip }">
        <AccountFilter :filters="filters" :ws="HARNESS_WORKSPACE" :focus-chip="focusChip" />
      </template>
    </FilterBar>
    <div class="flex flex-wrap items-center gap-2" role="group" aria-label="The invented server">
      <Button variant="outline" size="sm" @click="changeLedger">Change the ledger</Button>
      <Button variant="outline" size="sm" @click="failNext">Fail the next page</Button>
      <Button variant="outline" size="sm" :aria-pressed="account !== null" @click="toggleAccount"
        >Account filter</Button
      >
      <span class="text-muted-foreground text-sm">
        Errors recorded: <output id="recorded">{{ recorded.length }}</output>
      </span>
      <span class="text-muted-foreground text-sm">
        Last read: <output id="last-read" class="font-mono text-xs">{{ lastRead }}</output>
      </span>
      <span hidden>
        Rows of: <output id="list-input">{{ listInput }}</output>
      </span>
    </div>
    <!-- at least 18rem for the table: on a phone the wrapped filter bar would otherwise squeeze it to nothing (no row,
         no Tab stop; axe's scrollable-region-focusable at 360 px); the page scrolls instead -->
    <QueryState :state="state" noun="transactions" :columns="COLUMNS.length" table class="min-h-72 flex-1">
      <template #table>
        <DataTable
          ref="table"
          class="min-h-72 flex-1"
          label="Transactions"
          :columns="COLUMNS"
          :blocks="blocks"
          :total="pages.total.value"
          :noun="{ one: 'transaction', other: 'transactions' }"
          :read-key="readKey"
          :state="state"
          :paging="pages.paging.value"
          grid-lines="ledger"
          :sort="sort"
          :on-sort="onSort"
          :focus-filter="focusFilter"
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
