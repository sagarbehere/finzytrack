<script setup lang="ts">
// The dashboards page's frame (S2538, BB1a; B-boards Part A1 "The dashboards page", boards 1, 2 and 6; CAP-DASH-TABS,
// CAP-DASH-PICKER, CAP-DASH-URL, CAP-DASH-PARAMS): the open dashboards as tabs, each with its own choices in the
// address (`useTabs.ts`), "+" and its picker, ↻ (the shell's Refresh), and the shown dashboard (`DashboardView.vue`),
// within a boundary that keeps its faults to itself (`FaultBoundary.vue`).
// - **No dashboard open** ([UX4-D13]): one line and "Open a dashboard…". **None in the workspace**: one line, and Read
//   again, since a file put in the folder is then found; no list to open, so no button for one.
// - **Focus** ([UX4-D12]): a dashboard opened from the picker, its tab; a closed one, the tab shown now, else "Open a
//   dashboard…"; a choice keeps focus on its control.
import { Plus, RotateCw } from '@lucide/vue'
import { useEventListener } from '@vueuse/core'
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { useToday } from '../../components/app/filters/today'
import IconButton from '../../components/app/IconButton.vue'
import { KEYS } from '../../components/app/keyActions'
import { keysText } from '../../components/app/keyGroups'
import PageTabs from '../../components/app/PageTabs.vue'
import QueryState from '../../components/app/QueryState.vue'
import { useReadAgain } from '../../components/app/readAgain'
import { useTablePort } from '../../components/app/table/tablePort'
import { useQueryState } from '../../components/app/useQueryState'
import { Button } from '../../components/ui/button'
import BrokenFile from './BrokenFile.vue'
import DashboardPicker from './DashboardPicker.vue'
import DashboardView from './DashboardView.vue'
import FaultBoundary from './FaultBoundary.vue'
import { openItems, titleOf, useDashboards } from './reads'
import { useTabs } from './useTabs'

const ws = String(useRoute().params['ws'] ?? '')
const list = useDashboards(() => ws)
const state = useQueryState(list)
const items = computed(() => (list.data.value === undefined ? undefined : openItems(list.data.value.dashboards)))
const at = useTabs(ws, () => list.data.value?.dashboards)
const { tabs, shown } = at
const labels = computed(() =>
  tabs.value.open.flatMap((t) => {
    const item = items.value?.find((i) => i.id === t.id)
    return [{ id: t.id, label: item === undefined ? (t.file?.title ?? t.id) : titleOf(item) }]
  }),
)
/** The shown dashboard's file, when it cannot be shown now. */
const broken = computed(() => (shown.value === null ? null : at.brokenFile(shown.value)))
/** The day the page asks its runs on. It is read again at each choice, each tab and each return to the window, so a day
 * that ended meanwhile is asked anew then (no timer: a page nobody touches keeps the day it names, EP-33). */
const today = useToday()
const day = shallowRef<string>(today())
/** This computer's day when it was last read: a run that said another one is not asked to say it twice. */
let followed = day.value
function followToday(): void {
  const now = today()
  if (document.visibilityState === 'hidden' || now <= followed) return
  followed = now
  day.value = now
}
watch(shown, followToday)
useEventListener(window, 'focus', followToday)
useEventListener(document, 'visibilitychange', followToday)
const shownItem = computed(() => items.value?.find((i) => i.id === shown.value?.id) ?? null)

const readAgain = useReadAgain()
const { apple } = useTablePort()
const picking = ref(false)
const tabList = useTemplateRef<{ focusTab(id: string): void }>('tabList')
const opener = useTemplateRef<{ $el: HTMLElement }>('opener')

/** Focus on the tab shown, else on "Open a dashboard…", once it is drawn and the dialog or menu before it has gone. */
async function focusShown(): Promise<void> {
  await nextTick()
  await nextTick()
  if (shown.value !== null) tabList.value?.focusTab(shown.value.id)
  else opener.value?.$el.focus()
}
// A switch or a link leaves focus on this page's heading before the dashboards are read; it goes on to the shown
// dashboard's.
const root = useTemplateRef<HTMLElement>('root')
const heading = useTemplateRef<HTMLElement>('heading')
watch(shown, () => {
  if (heading.value !== null && document.activeElement === heading.value)
    void nextTick(() => root.value?.querySelector<HTMLElement>('h1')?.focus())
})
async function onPick(id: string): Promise<void> {
  picking.value = false
  await at.open(id)
  await focusShown()
}
async function onClose(id: string): Promise<void> {
  await at.close(id)
  await focusShown()
}
</script>

<template>
  <div ref="root" class="flex min-h-0 flex-1 flex-col gap-4">
    <PageTabs
      v-if="shown && (shownItem || broken)"
      ref="tabList"
      label="Dashboards"
      closable
      movable
      :tabs="labels"
      :model-value="shown.id"
      @update:model-value="void at.open($event)"
      @close="void onClose($event)"
      @move="at.move"
    >
      <template #after>
        <IconButton size="icon-sm" label="Open a dashboard" @click="picking = true"><Plus /></IconButton>
      </template>
      <template v-if="readAgain" #actions>
        <IconButton
          size="icon-sm"
          label="Read again"
          :shortcut="keysText(KEYS.shell.refresh, apple)"
          @click="readAgain()"
          ><RotateCw
        /></IconButton>
      </template>
      <FaultBoundary v-if="shownItem" :key="shown.id" :of="[shown.query, shownItem]">
        <DashboardView v-model:day="day" :ws="ws" :item="shownItem" :query="shown.query" @choose="at.choose" />
      </FaultBoundary>
      <BrokenFile v-else-if="broken" :title="shown.file?.title ?? shown.id" :file="broken" />
    </PageTabs>
    <template v-else>
      <h1 ref="heading" tabindex="-1" class="text-page-title tracking-title font-bold focus-visible:outline-2">
        Dashboards
      </h1>
      <QueryState :state="state" noun="dashboards" :columns="1" table>
        <template #table>
          <div v-if="items?.length === 0" class="flex flex-col items-start gap-3">
            <p>This workspace has no dashboards yet.</p>
            <Button v-if="readAgain" variant="outline" @click="readAgain()">Read again</Button>
          </div>
          <div v-else-if="items && tabs.open.length === 0" class="flex flex-col items-start gap-3">
            <p>No dashboard open.</p>
            <Button ref="opener" @click="picking = true">Open a dashboard…</Button>
          </div>
        </template>
      </QueryState>
    </template>
    <DashboardPicker
      v-model:open="picking"
      :items="items ?? []"
      :open-ids="tabs.open.map((t) => t.id)"
      @pick="void onPick($event)"
    />
  </div>
</template>
