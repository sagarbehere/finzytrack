<script setup lang="ts">
// The perf specimen's page (S0242, BL-0413; A-transactions.md B.1.13): the DataTable over `useCursorPages` with the
// app's own page bound (`DESKTOP_CACHE_BOUNDS.maxListPages`: no `maxPages` here), reading `transactions.list` through
// the real API layer, decoder and QueryClient from the invented server (`../gallery/listServer.ts`, INV-23), as the
// Transactions page will. Perf build only (`perf.html`); the perf project measures P5-P7 on it.
import { computed } from 'vue'

import { useApi } from '../../api/client'
import { useCursorPages } from '../../api/pages'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import { useQueryState } from '../../components/app/useQueryState'
import { listBlockMaker } from '../gallery/listBlocks'
import { COLUMNS, HARNESS_WORKSPACE } from '../gallery/tableSpecimen'

const LIST = '/api/w/{ws}/ops/transactions.list' as const

const api = useApi()
const pages = useCursorPages(
  api,
  LIST,
  { path: { ws: HARNESS_WORKSPACE } },
  { key: (b) => `${b.id}\u0000${b.content_hash}` },
)
const blockOf = listBlockMaker()
const blocks = computed(() => (pages.items.value ?? []).map(blockOf))
const state = useQueryState(pages.query, { isEmpty: (rows) => rows.length === 0 })
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Performance specimen</h1>
    <QueryState :state="state" noun="transactions" :columns="COLUMNS.length" table class="min-h-72 flex-1">
      <template #table>
        <DataTable
          class="min-h-72 flex-1"
          label="Transactions"
          :columns="COLUMNS"
          :blocks="blocks"
          :total="pages.total.value"
          :noun="{ one: 'transaction', other: 'transactions' }"
          read-key="transactions.list"
          :state="state"
          :paging="pages.paging.value"
          grid-lines="ledger"
        />
      </template>
    </QueryState>
  </div>
</template>
