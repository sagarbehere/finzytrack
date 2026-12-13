<script setup lang="ts">
// The gallery's tree page (S0312; A-accounts.md B.7 "Shared", B.10 UI0a; board 1): an invented account tree in the
// DataTable's tree rows, at `/dev/gallery/tree` (`?rows=N` adds N invented accounts under Expenses:Spread, default 0;
// `?theme=`), inside the gallery's shell harness on the Accounts page. Expand all and Collapse all as board 1's
// link-buttons; Enter opens ("Opened:"). Invented data only (INV-23).
import { ref } from 'vue'

import DataTable from '../../components/app/table/DataTable.vue'
import { useTreeRows } from '../../components/app/table/useTreeRows'
import { Button } from '../../components/ui/button'
import { TREE_COLUMNS, makeAccountTree, type GalleryAccount } from './treeSpecimen'

const params = new URLSearchParams(window.location.search)
const EXTRA = Math.max(0, Math.min(20_000, Number.parseInt(params.get('rows') ?? '0', 10) || 0))

const roots = makeAccountTree(EXTRA)
const { blocks, tree } = useTreeRows(() => roots, {
  tableId: 'gallery-accounts',
  depth: 1,
  name: (a) => a.leaf,
})
const opened = ref('none')
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Accounts</h1>
    <p class="text-muted-foreground text-sm">
      Opened: <output id="opened">{{ opened }}</output>
    </p>
    <DataTable
      class="min-h-72 flex-1"
      label="Accounts"
      :columns="TREE_COLUMNS"
      :blocks="blocks"
      :noun="{ one: 'account', other: 'accounts' }"
      read-key="accounts.list"
      table-id="gallery-accounts"
      :tree="tree"
      :on-open="(a: GalleryAccount) => (opened = a.name)"
    >
      <template #toolbar>
        <Button variant="link" size="sm" class="px-0" @click="tree.expandAll()">Expand all</Button>
        <Button variant="link" size="sm" class="px-0" @click="tree.collapseAll()">Collapse all</Button>
      </template>
    </DataTable>
  </div>
</template>
