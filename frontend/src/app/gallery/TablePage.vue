<script setup lang="ts">
// The gallery's table page (S0223; A-transactions.md Part B, B.1.4-B.1.5, B.1.13): the DataTable in row mode with the
// transaction grid's columns of the approved mock-up (v13, board 10's ledger grid, variant B), at `/dev/gallery/table`
// (`?blocks=N` for the count, default 200; `?theme=`). Invented transactions only (INV-23). Its own app, like the
// gallery: it mounts the toasts, provides the table's port (the real clipboard), and runs the shell's keymap so a test
// sees which shell shortcuts still arrive from the table. "New data" replaces every block with an equal new object
// (a refetch); "Drop the first block" removes one; "Change the filter" changes the read key.
import { computed, ref, shallowRef, useTemplateRef } from 'vue'

import DataTable from '../../components/app/table/DataTable.vue'
import { provideTablePort } from '../../components/app/table/tablePort'
import ToastHost from '../../components/app/ToastHost.vue'
import { focusToasts } from '../../components/app/useToasts'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'
import { copyText } from '../../platform/clipboard'
import { isApplePlatform } from '../../platform/os'
import type { ShortcutAction } from '../shell/keymap'
import { useShortcuts } from '../shell/useShortcuts'
import { COLUMNS, makeBlocks, type Txn } from './tableSpecimen'

const params = new URLSearchParams(window.location.search)
const forced = params.get('theme')
if (forced === 'dark' || forced === 'light') document.documentElement.classList.toggle('dark', forced === 'dark')
const COUNT = Math.max(0, Math.min(20000, Number.parseInt(params.get('blocks') ?? '200', 10) || 0))

const apple = isApplePlatform()
provideTablePort({ copy: copyText, apple })
const shell = ref('none')
useShortcuts(apple, (action: ShortcutAction) => {
  shell.value = action.kind === 'page' ? `page ${action.page}` : action.kind
  if (action.kind === 'toasts') focusToasts()
})

const blocks = shallowRef(makeBlocks(COUNT))
const readKey = ref('filter=all')
const opened = ref('none')
const filter = useTemplateRef<InstanceType<typeof Input>>('filter')
const selected = ref(0)
function refetch(): void {
  blocks.value = makeBlocks(COUNT)
}
function dropFirst(): void {
  blocks.value = blocks.value.slice(1)
}
function changeFilter(): void {
  readKey.value = readKey.value === 'filter=all' ? 'filter=other' : 'filter=all'
}
const total = computed(() => COUNT + 1000)
function focusFilter(): void {
  const el: unknown = filter.value?.$el
  if (el instanceof HTMLElement) el.focus()
}
</script>

<template>
  <main class="bg-background text-foreground flex h-screen flex-col gap-3 px-8 py-6">
    <h1 class="text-page-title tracking-title font-bold">Transactions</h1>
    <div class="flex flex-wrap items-center gap-2">
      <Input ref="filter" type="search" aria-label="Filter" class="w-60" placeholder="Payee, narration…" />
      <Button variant="outline" size="sm" @click="refetch">New data</Button>
      <Button variant="outline" size="sm" @click="dropFirst">Drop the first block</Button>
      <Button variant="outline" size="sm" @click="changeFilter">Change the filter</Button>
      <span class="text-muted-foreground text-sm">
        Opened: <output id="opened">{{ opened }}</output> · Shell: <output id="shell">{{ shell }}</output> · Selected:
        <output id="selected">{{ selected }}</output>
      </span>
    </div>
    <DataTable
      class="flex-1"
      label="Transactions"
      :columns="COLUMNS"
      :blocks="blocks"
      :total="total"
      :noun="{ one: 'transaction', other: 'transactions' }"
      :read-key="readKey"
      selectable
      grid-lines="ledger"
      :on-open="(b: Txn) => (opened = `#${String(b.n)} ${b.payee}`)"
      :focus-filter="focusFilter"
      @selection-change="(s) => (selected = s.all ? -1 : s.ids.size)"
    />
    <ToastHost :apple="apple" />
  </main>
</template>
