<script setup lang="ts">
// The gallery's cards page (S0249; S-U2 D7, EP-31, board 3): a list of invented changes in the DataTable's row mode, as
// Activity will show them (U2-5), at `/dev/gallery/cards` (`?blocks=N`, default 200; `?theme=`), inside the gallery's
// shell harness (`GalleryShell.vue`). Under 640 px of the table's own width the rows are two-line cards, each with its
// checkbox and ⋯ always shown; wider, the table. Selectable, with a ⋯ menu, Enter opens ("Opened:"). Invented data only
// (INV-23).
import { ref } from 'vue'

import { chordOf, pageKey } from '../../components/app/keyGroups'
import DataTable from '../../components/app/table/DataTable.vue'
import type { RowMenuItem } from '../../components/app/table/RowMenu.vue'
import { GALLERY_KEYS } from './galleryKeys'
import { CHANGE_CARDS, CHANGE_COLUMNS, makeChanges, type Change } from './changesSpecimen'

const params = new URLSearchParams(window.location.search)
const COUNT = Math.max(0, Math.min(5000, Number.parseInt(params.get('blocks') ?? '200', 10) || 0))

const blocks = makeChanges(COUNT)
const opened = ref('none')
const selected = ref(0)
const rowLabel = (c: Change) => `${c.who}, ${c.when}`
const rowMenu = (c: Change): readonly RowMenuItem[] => [
  { label: 'Open', run: () => (opened.value = `#${String(c.n)}`) },
  {
    label: 'Looks right',
    keys: chordOf(GALLERY_KEYS.cards.looks_right),
    run: () => (opened.value = `reviewed #${String(c.n)}`),
  },
]
const keys = [
  pageKey(
    GALLERY_KEYS.cards.looks_right,
    ({ block }: { block: Change | null }) => (opened.value = block === null ? 'none' : `reviewed #${String(block.n)}`),
  ),
]
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3 px-8 py-6">
    <h1 tabindex="-1" class="text-page-title tracking-title font-bold">Activity</h1>
    <p class="text-muted-foreground text-sm">
      Opened: <output id="opened">{{ opened }}</output> · Selected: <output id="selected">{{ selected }}</output>
    </p>
    <DataTable
      class="min-h-0 flex-1"
      label="Changes"
      :columns="CHANGE_COLUMNS"
      :blocks="blocks"
      :total="COUNT"
      :noun="{ one: 'change', other: 'changes' }"
      read-key="changes.list"
      selectable
      :cards="CHANGE_CARDS"
      :row-menu="rowMenu"
      :row-label="rowLabel"
      :keys="keys"
      :on-open="(c: Change) => (opened = `#${String(c.n)}`)"
      @selection-change="(s) => (selected = s.all ? -1 : s.ids.size)"
    />
  </div>
</template>
