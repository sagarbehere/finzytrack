<script setup lang="ts">
// The gallery's table page (S0223, S0233; A-transactions.md Part B, B.1.4-B.1.5, B.1.11, B.1.13): the DataTable in row
// mode with the transaction grid's columns of the approved mock-up (v13, board 10's ledger grid, variant B), at
// `/dev/gallery/table` (`?blocks=N` for the count, default 200; `?theme=`), inside the gallery's shell harness
// (`GalleryShell.vue`, T6), which gives the shell's keys, the `?` list and the router. Invented transactions only
// (INV-23). "New data" replaces every block with an equal new object (a refetch); "Drop the first block" removes one;
// "Change the filter" changes the route's query (the read key), which asks nothing; "Make an unsaved edit" holds an
// unsaved edit, so leaving the page asks first. The state buttons put the read in a state through QueryState's table
// mode (S0233): loading, empty, reading again, a failed re-read.
// S0224 (focus restore): the page's keys `x` (drop this row: the data read again without it), `l` (the same in a
// moment, to open the ⋯ menu first) and `g` (the same rows read again, as a stale cursor's restart gives them), and
// the ⋯ menu's "Delete…", which asks first and gives the dialog's focus back through the table's `activeCell()`.
// S0225: the table's id "transactions" gives it the Columns button (its settings kept under the harness's invented
// workspace key) and the density toggle; Flag and Memo are hidden until shown. Tab from "Change the filter" reaches
// the Columns button, and the table after it.
import { computed, ref, shallowRef, useTemplateRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { clientError } from '../../api/errors'
import EmptyState from '../../components/app/EmptyState.vue'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import type { RowMenuItem } from '../../components/app/table/RowMenu.vue'
import type { TableBlock } from '../../components/app/table/types'
import { useConfirm } from '../../components/app/useConfirm'
import { useQueryState, type QueryLike } from '../../components/app/useQueryState'
import { useUnsavedGuard } from '../../components/app/useUnsavedGuard'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { COLUMNS, makeBlocks, type Txn } from './tableSpecimen'

type Blocks = readonly TableBlock<Txn, unknown>[]

const params = new URLSearchParams(window.location.search)
const COUNT = Math.max(0, Math.min(20000, Number.parseInt(params.get('blocks') ?? '200', 10) || 0))

const route = useRoute()
const router = useRouter()

// A read the page drives by hand, as `useQuery` would give it (no server).
const data = shallowRef<Blocks | undefined>(makeBlocks(COUNT))
const error = shallowRef<unknown>(null)
const isFetching = shallowRef(false)
const query: QueryLike<Blocks> = {
  data,
  error,
  isFetching,
  dataUpdatedAt: shallowRef(1_796_135_520_000),
  errorUpdatedAt: shallowRef(1_796_135_580_000),
  refetch() {
    error.value = null
    isFetching.value = false
    return Promise.resolve()
  },
}
const state = useQueryState(query, { isEmpty: (rows) => rows.length === 0 })
const blocks = computed(() => data.value ?? [])

function refetch(): void {
  data.value = makeBlocks(COUNT)
}
function dropFirst(): void {
  data.value = blocks.value.slice(1)
}
function loading(): void {
  data.value = undefined
  error.value = null
  isFetching.value = true
}
function empty(): void {
  data.value = []
  error.value = null
  isFetching.value = false
}
function readAgain(): void {
  if (data.value === undefined) data.value = makeBlocks(COUNT)
  isFetching.value = true
}
function failAgain(): void {
  if (data.value === undefined) data.value = makeBlocks(COUNT)
  isFetching.value = false
  error.value = clientError('CLIENT_NETWORK')
}
function showData(): void {
  data.value = makeBlocks(COUNT)
  error.value = null
  isFetching.value = false
}

// The filter lives in the route's query: changing it is a new read, and asks no question.
const readKey = computed(() => `filter=${typeof route.query['filter'] === 'string' ? route.query['filter'] : 'all'}`)
function changeFilter(): void {
  void router.replace({ query: { filter: readKey.value === 'filter=all' ? 'other' : 'all' } })
}

const dirty = ref(false)
useUnsavedGuard(dirty)

const total = computed(() => COUNT + 1000)
const opened = ref('none')
const selected = ref(0)
const filter = useTemplateRef<InstanceType<typeof Input>>('filter')
function focusFilter(): void {
  const el: unknown = filter.value?.$el
  if (el instanceof HTMLElement) el.focus()
}
const rowLabel = (b: Txn) => `${b.payee}, ${b.date}`

// S0224: rows that leave the data, by the page's keys and the menu's "Delete…".
const table = useTemplateRef<{ activeCell(): HTMLElement | null }>('table')
const reads = ref(0)
function drop(b: Txn): void {
  data.value = blocks.value.filter((x) => x.block.n !== b.n)
}
const confirm = useConfirm()
async function askDelete(b: Txn): Promise<void> {
  const yes = await confirm(
    { title: 'Delete this transaction?', body: rowLabel(b), action: 'Delete', destructive: true },
    { returnFocus: () => table.value?.activeCell() ?? null },
  )
  if (yes) drop(b)
}
const rowMenu = (b: Txn): readonly RowMenuItem[] => [
  { label: 'Show details', keys: { key: 'o' }, run: () => (opened.value = `details #${String(b.n)}`) },
  { label: 'Show in Activity', keys: { key: 'h' }, run: () => (opened.value = `activity #${String(b.n)}`) },
  {
    label: 'Delete…',
    run: () => {
      void askDelete(b)
    },
  },
]
const keyFor = (what: string, key: string) => ({
  key: { key },
  label: what === 'details' ? 'Show details' : 'Show in Activity',
  run: ({ block }: { block: Txn | null }) => (opened.value = block === null ? 'none' : `${what} #${String(block.n)}`),
})
const keys = [
  keyFor('details', 'o'),
  keyFor('activity', 'h'),
  {
    key: { key: 'x' },
    label: 'Drop this row',
    run: ({ block }: { block: Txn | null }) => {
      if (block !== null) drop(block)
    },
  },
  {
    key: { key: 'l' },
    label: 'Drop this row in a moment',
    run: ({ block }: { block: Txn | null }) => {
      if (block !== null)
        setTimeout(() => {
          drop(block)
        }, 1000)
    },
  },
  {
    key: { key: 'g' },
    label: 'Read the same rows again',
    run: () => {
      // a new array holding the same block objects, as Vue Query's structural sharing gives a read that found the
      // same rows (a stale cursor's restart, a refetch); "New data" makes every block a new object (BL-0403)
      reads.value += 1
      data.value = [...blocks.value]
    },
  },
]
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Transactions</h1>
    <div class="flex flex-wrap items-center gap-2" role="group" aria-label="The read’s state">
      <Button variant="ghost" size="sm" @click="loading">Loading</Button>
      <Button variant="ghost" size="sm" @click="empty">Empty</Button>
      <Button variant="ghost" size="sm" @click="readAgain">Reading again</Button>
      <Button variant="ghost" size="sm" @click="failAgain">Re-read failed</Button>
      <Button variant="ghost" size="sm" @click="showData">Data</Button>
      <Button variant="outline" size="sm" :aria-pressed="dirty" @click="dirty = !dirty">Make an unsaved edit</Button>
      <span class="text-muted-foreground text-sm">
        Opened: <output id="opened">{{ opened }}</output> · Selected: <output id="selected">{{ selected }}</output> ·
        Read again: <output id="reads">{{ reads }}</output>
      </span>
    </div>
    <!-- the last controls before the table's own toolbar: Tab from "Change the filter" reaches Columns, then the table -->
    <div class="flex flex-wrap items-center gap-2">
      <Input ref="filter" type="search" aria-label="Filter" class="w-60" placeholder="Payee, narration…" />
      <Button variant="outline" size="sm" @click="refetch">New data</Button>
      <Button variant="outline" size="sm" @click="dropFirst">Drop the first block</Button>
      <Button variant="outline" size="sm" @click="changeFilter">Change the filter</Button>
    </div>
    <QueryState :state="state" noun="transactions" :columns="COLUMNS.length" table class="min-h-0 flex-1">
      <template #table>
        <DataTable
          ref="table"
          class="min-h-0 flex-1"
          label="Transactions"
          :columns="COLUMNS"
          :blocks="blocks"
          :total="total"
          :noun="{ one: 'transaction', other: 'transactions' }"
          :read-key="readKey"
          table-id="transactions"
          density-toggle
          :state="state"
          selectable
          grid-lines="ledger"
          :row-menu="rowMenu"
          :row-label="rowLabel"
          :keys="keys"
          :on-open="(b: Txn) => (opened = `#${String(b.n)} ${b.payee}`)"
          :focus-filter="focusFilter"
          @selection-change="(s) => (selected = s.all ? -1 : s.ids.size)"
        >
          <template #empty>
            <EmptyState
              title="No transactions match these filters."
              body="Clear a filter or choose a longer period."
              action="Show all"
              @action="showData"
            />
          </template>
        </DataTable>
      </template>
    </QueryState>
  </div>
</template>
