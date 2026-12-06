<script setup lang="ts">
// The gallery's table page (S0223, S0233; A-transactions.md Part B, B.1.4-B.1.5, B.1.11, B.1.13): the DataTable in row
// mode with the transaction grid's columns of the approved mock-up (v13, board 10's ledger grid, variant B), at
// `/dev/gallery/table` (`?blocks=N` for the count, default 200; `?theme=`), inside the gallery's shell harness
// (`GalleryShell.vue`, T6), which gives the shell's keys, the `?` list and the router. Invented transactions only
// (INV-23). "New data" replaces every block with an equal new object (a refetch); "Drop the first block" removes one;
// "Change the filter" changes the route's query (the read key), which asks nothing; "Make an unsaved edit" holds an
// unsaved edit, so leaving the page asks first. The state buttons put the read in a state through QueryState's table
// mode (S0233): loading, empty, reading again, a failed re-read.
// S0224 (focus restore): the page's keys ⌥X (drop this row: the data read again without it), ⌥L (the same in a
// moment, to open the ⋯ menu first) and ⌥G (the same rows read again, as a stale cursor's restart gives them), and
// the ⋯ menu's "Delete…", which asks first and gives the dialog's focus back through the table's `activeCell()`.
// S0225: the table's id "transactions" gives it the Columns button (its settings kept under the harness's invented
// workspace key) and the density toggle; Flag and Memo are hidden until shown. Tab from "Change the filter" reaches
// the Columns button, and the table after it.
// S0237: Date, Payee and Amount sort from their headers; the page sorts its invented rows as the server would (a
// stand-in for S-Q's `sort` and `direction`, shared-layer §5 SQ5, with a stable id as the tie-break; the read's own
// order until a header is pressed). `?mode=cell` shows the same table in cell mode: Date, Payee, Narration, Account and Amount are edited
// with the plain text editor, each kept edit makes a new block object (O3) and shows in "Last change". The page's
// letter shortcuts are ⌥+letter in both modes (owner, 2026-12-04: "Typing always edits; the shortcuts move to
// ⌥+letter everywhere on the grid").
// S0249: `?groups=1` groups the rows as ChangeView will (S-U2 B.4; boards 2, 4, 5): #1-#3 "Added", the last two
// "Removed", the rest "Changed", each header with the group's count of the rows the page holds (a page's count, as the
// server's would be); "Drop the first block" empties Added in three presses.
import { computed, ref, shallowRef, useTemplateRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { clientError } from '../../api/errors'
import EmptyState from '../../components/app/EmptyState.vue'
import QueryState from '../../components/app/QueryState.vue'
import DataTable from '../../components/app/table/DataTable.vue'
import type { RowMenuItem } from '../../components/app/table/RowMenu.vue'
import type { CellEdit, TableBlock, TableGroup, TableSort } from '../../components/app/table/types'
import { useConfirm } from '../../components/app/useConfirm'
import { useQueryState, type QueryLike } from '../../components/app/useQueryState'
import { useUnsavedGuard } from '../../components/app/useUnsavedGuard'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { parseMoney, splitMoney, type Money } from '../../domain/money'
import { COLUMNS, makeBlocks, type Posting, type Txn } from './tableSpecimen'

type Blocks = readonly TableBlock<Txn, Posting>[]

const params = new URLSearchParams(window.location.search)
const COUNT = Math.max(0, Math.min(20000, Number.parseInt(params.get('blocks') ?? '200', 10) || 0))
const MODE = params.get('mode') === 'cell' ? 'cell' : 'row'
const GROUPED = params.get('groups') === '1'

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

// The sort, as the server would apply it (S0237); none at first: the rows keep the read's own order, which the earlier
// gallery flows rely on.
const sort = ref<TableSort | null>(null)
/** The largest absolute amount of a block's postings, as its integer and fraction digits (no number parsing). */
function largest(b: TableBlock<Txn, Posting>): { integer: string; fraction: string } {
  let best = { integer: '0', fraction: '' }
  for (const l of b.lines) {
    const p = splitMoney(l.amount)
    const integer = p.integer.replace(/^0+(?=.)/, '')
    if (compareDigits({ integer, fraction: p.fraction }, best) > 0) best = { integer, fraction: p.fraction }
  }
  return best
}
function compareDigits(a: { integer: string; fraction: string }, b: { integer: string; fraction: string }): number {
  if (a.integer.length !== b.integer.length) return a.integer.length - b.integer.length
  if (a.integer !== b.integer) return a.integer < b.integer ? -1 : 1
  const width = Math.max(a.fraction.length, b.fraction.length)
  const fa = a.fraction.padEnd(width, '0')
  const fb = b.fraction.padEnd(width, '0')
  return fa === fb ? 0 : fa < fb ? -1 : 1
}
function compareBlocks(a: TableBlock<Txn, Posting>, b: TableBlock<Txn, Posting>): number {
  switch (sort.value?.key) {
    case 'amount':
      return compareDigits(largest(a), largest(b))
    case 'payee': {
      const pa = a.block.payee.toLowerCase()
      const pb = b.block.payee.toLowerCase()
      return pa === pb ? 0 : pa < pb ? -1 : 1
    }
    default:
      return a.block.date === b.block.date ? 0 : a.block.date < b.block.date ? -1 : 1
  }
}
const blocks = computed((): Blocks => {
  const rows = data.value ?? []
  if (sort.value === null) return rows
  const sign = sort.value.direction === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => sign * (compareBlocks(a, b) || a.block.n - b.block.n))
})
// S0249: the groups, by the transaction's number (stable across a sort only by accident: the gallery sorts no groups)
const groupIdOf = (t: Txn): 'added' | 'changed' | 'removed' =>
  t.n <= 3 ? 'added' : t.n > COUNT - 2 ? 'removed' : 'changed'
const LABELS = { added: 'Added', changed: 'Changed', removed: 'Removed' } as const
const groupOf = computed(() => {
  if (!GROUPED) return null
  const counts = { added: 0, changed: 0, removed: 0 }
  for (const b of blocks.value) counts[groupIdOf(b.block)] += 1
  return (t: Txn): TableGroup => {
    const id = groupIdOf(t)
    return { id, label: LABELS[id], count: counts[id] }
  }
})
function onSort(next: TableSort): void {
  sort.value = next
}

// Cell mode's kept edits (S0237): a new block object for the edited one, as the page's draft would give.
const lastChange = ref('none')
function onCommit(edit: CellEdit): void {
  const rows = data.value ?? []
  data.value = rows.map((b) => (b.id === edit.blockId ? edited(b, edit) : b))
  lastChange.value = `${edit.columnId} of ${edit.blockId}${edit.line === null ? '' : ` line ${String(edit.line + 1)}`}: ${edit.value}`
}
function edited(b: TableBlock<Txn, Posting>, edit: CellEdit): TableBlock<Txn, Posting> {
  if (edit.line === null) {
    const field = edit.columnId as 'date' | 'payee' | 'narration'
    return { ...b, block: { ...b.block, [field]: edit.value } }
  }
  const amount: Money | null = edit.columnId === 'amount' ? parseMoney(edit.value) : null
  const lines = b.lines.map((l, i) => {
    if (i !== edit.line) return l
    if (edit.columnId === 'account') return { ...l, account: edit.value }
    return amount === null ? l : { ...l, amount }
  })
  return { ...b, lines }
}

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
  { label: 'Show details', keys: { key: 'o', alt: true }, run: () => (opened.value = `details #${String(b.n)}`) },
  { label: 'Show in Activity', keys: { key: 'h', alt: true }, run: () => (opened.value = `activity #${String(b.n)}`) },
  {
    label: 'Delete…',
    run: () => {
      void askDelete(b)
    },
  },
]
const keyFor = (what: string, key: string) => ({
  key: { key, alt: true },
  label: what === 'details' ? 'Show details' : 'Show in Activity',
  run: ({ block }: { block: Txn | null }) => (opened.value = block === null ? 'none' : `${what} #${String(block.n)}`),
})
const keys = [
  keyFor('details', 'o'),
  keyFor('activity', 'h'),
  {
    // ⌥U: a dead key on a US Mac, matched by its place (S0237)
    key: { key: 'u', alt: true },
    label: 'Mark this row',
    run: ({ block }: { block: Txn | null }) => (opened.value = block === null ? 'none' : `marked #${String(block.n)}`),
  },
  {
    key: { key: 'x', alt: true },
    label: 'Drop this row',
    run: ({ block }: { block: Txn | null }) => {
      if (block !== null) drop(block)
    },
  },
  {
    key: { key: 'l', alt: true },
    label: 'Drop this row in a moment',
    run: ({ block }: { block: Txn | null }) => {
      if (block !== null)
        setTimeout(() => {
          drop(block)
        }, 1000)
    },
  },
  {
    key: { key: 'g', alt: true },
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
        Read again: <output id="reads">{{ reads }}</output> · Sort:
        <output id="sort">{{ sort === null ? 'none' : `${sort.key} ${sort.direction}` }}</output> · Last change:
        <output id="change">{{ lastChange }}</output>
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
          :mode="MODE"
          :sort="sort"
          :on-sort="onSort"
          :on-commit="onCommit"
          :group-of="groupOf"
          :on-open="MODE === 'cell' ? null : (b: Txn) => (opened = `#${String(b.n)} ${b.payee}`)"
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
