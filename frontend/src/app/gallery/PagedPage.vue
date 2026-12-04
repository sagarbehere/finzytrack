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
import { useQuery } from '@tanstack/vue-query'
import { computed, inject, ref } from 'vue'

import { readAnswerQuery, useApi } from '../../api/client'
import type { ReadParams } from '../../api/keys'
import { useCursorPages } from '../../api/pages'
import EmptyState from '../../components/app/EmptyState.vue'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import TotalsFooter from '../../components/app/table/TotalsFooter.vue'
import type { TableBlock, TableSort } from '../../components/app/table/types'
import { useQueryState } from '../../components/app/useQueryState'
import { Button } from '../../components/ui/button'
import { parseMoney } from '../../domain/money'
import { useErrors } from '../errors'
import { PAGED_SERVER } from './listServer'
import { COLUMNS, HARNESS_WORKSPACE, type Posting, type Txn } from './tableSpecimen'

const LIST = '/api/w/{ws}/ops/transactions.list' as const
const TOTALS = '/api/w/{ws}/ops/transactions.totals' as const

const server = inject(PAGED_SERVER, null)
// what the app's error path recorded (each would be a toast or the error dialog in the app): the reads here keep their
// errors as state, so this stays 0 (the e2e reads it)
const recorded = useErrors().notices
const api = useApi()

const sort = ref<TableSort>({ key: 'date', direction: 'desc' })
const account = ref<string | null>(null)
const filters = computed(() => ({
  ...(account.value === null ? {} : { account: account.value, account_match: 'subtree' as const }),
}))
const listParams = computed((): ReadParams<typeof LIST> => ({
  path: { ws: HARNESS_WORKSPACE },
  query: {
    ...filters.value,
    sort: sort.value.key as 'date' | 'amount' | 'payee',
    direction: sort.value.direction,
  },
}))
const totalsParams = computed((): ReadParams<typeof TOTALS> => ({
  path: { ws: HARNESS_WORKSPACE },
  query: filters.value,
}))

const pages = useCursorPages(api, LIST, listParams, { key: (b) => `${b.id}\u0000${b.content_hash}`, maxPages: 3 })
type Item = NonNullable<typeof pages.items.value>[number]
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
  account.value = account.value === null ? 'Expenses' : null
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Transactions</h1>
    <div class="flex flex-wrap items-center gap-2" role="group" aria-label="The invented server">
      <Button variant="outline" size="sm" @click="changeLedger">Change the ledger</Button>
      <Button variant="outline" size="sm" @click="failNext">Fail the next page</Button>
      <Button variant="outline" size="sm" :aria-pressed="account !== null" @click="toggleAccount"
        >Account filter</Button
      >
      <span class="text-muted-foreground text-sm">
        Errors recorded: <output id="recorded">{{ recorded.length }}</output>
      </span>
    </div>
    <QueryState :state="state" noun="transactions" :columns="COLUMNS.length" table class="min-h-0 flex-1">
      <template #table>
        <DataTable
          class="min-h-0 flex-1"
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
          :on-sort="(s: TableSort) => (sort = s)"
        >
          <template #empty>
            <EmptyState title="No transactions match these filters." body="Clear a filter or choose a longer period." />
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
      :account="account === null ? null : { name: account, match: 'subtree' }"
      @retry="totals.refetch()"
    />
  </div>
</template>
