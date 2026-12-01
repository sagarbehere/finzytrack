<script setup lang="ts">
// The gallery's forms, tabs and tooltips (S0200), the states of the forms canvas the owner approved on 2026-12-01:
// tabs (F10a, F11a) whose Prices tab holds the "Add price" form inline (help, the optional mark, an error after Save
// with focus on it, a server's answer on Price); the same form in a dialog opened from a holding's row (Commodity
// read-only, Currency disabled with its reason: F7a; "Discard unsaved changes?" when edited); and icon buttons whose
// tooltips must not be clipped (L9.M-6): at the top edge of a card that clips and is placed by a transform (the M7
// dashboard grid's case), inside a card that scrolls sideways, and inside a dialog whose body scrolls. The gallery is
// its own app, so it shows the error path's toasts itself. Every word and figure is invented (INV-23).
import { Copy } from '@lucide/vue'
import { ref } from 'vue'

import DialogShell from '../../components/app/DialogShell.vue'
import IconButton from '../../components/app/IconButton.vue'
import PageTabs from '../../components/app/PageTabs.vue'
import { Button } from '../../components/ui/button'
import { useErrors } from '../errors'
import { showErrorToasts } from '../errors/toasts'
import AddPriceForm from './AddPriceForm.vue'

showErrorToasts(useErrors())

const TABS = [
  { id: 'prices', label: 'Prices' },
  { id: 'statement', label: 'Statement' },
  { id: 'setup', label: 'Setup & metadata' },
]
const tab = ref('prices')
const status = ref('Nothing added yet.')

const formOpen = ref(false)
const dirty = ref(false)
const busy = ref(false)
const form = ref<InstanceType<typeof AddPriceForm> | null>(null)
function openForm(): void {
  form.value?.reset()
  formOpen.value = true
}
function added(text: string): void {
  status.value = text
  formOpen.value = false
}

const historyOpen = ref(false)
const HISTORY = Array.from({ length: 24 }, (_, i) => ({
  date: `2026-11-${String(30 - i).padStart(2, '0')}`,
  price: `${String(1234 - i * 3)}.50`,
}))
const copied = ref('')
</script>

<template>
  <section aria-labelledby="g-forms" class="flex flex-col gap-4 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-forms" class="font-semibold">Forms and tabs</h3>
    <PageTabs v-model="tab" :tabs="TABS" label="Commodity ACME">
      <div v-if="tab === 'prices'" class="max-w-md">
        <AddPriceForm @cancel="status = 'Cancelled.'" @added="status = $event" />
      </div>
      <p v-else-if="tab === 'statement'" class="text-muted-foreground">No statement for ACME yet.</p>
      <p v-else class="text-muted-foreground">ACME is priced in USD.</p>
    </PageTabs>
    <div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
      <Button variant="outline" @click="openForm">Add price from a holding…</Button>
      <p role="status" class="text-sm text-muted-foreground">{{ status }}</p>
    </div>
    <DialogShell v-model:open="formOpen" title="Add price" :dirty="dirty" :busy="busy">
      <AddPriceForm
        ref="form"
        v-model:dirty="dirty"
        v-model:busy="busy"
        fixed
        @cancel="formOpen = false"
        @added="added"
      />
    </DialogShell>
  </section>

  <section aria-labelledby="g-tips" class="flex flex-col gap-4 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-tips" class="font-semibold">Tooltips are not clipped</h3>
    <div class="flex flex-wrap items-start gap-4">
      <div
        id="g-clipping-card"
        class="flex w-56 transform-gpu items-start justify-between overflow-hidden rounded-lg border border-border p-2"
      >
        <span class="text-sm">A card that clips (a dashboard widget)</span>
        <IconButton label="Copy price" size="icon-sm" @click="copied = 'Copied (not really).'"><Copy /></IconButton>
      </div>
      <div id="g-scrolling-card" class="w-56 overflow-x-auto rounded-lg border border-border p-2">
        <div class="flex w-120 items-center gap-2">
          <IconButton label="Copy row" size="icon-sm" @click="copied = 'Copied (not really).'"><Copy /></IconButton>
          <span class="text-sm">A card that scrolls sideways, wider than its box.</span>
        </div>
      </div>
      <Button variant="outline" @click="historyOpen = true">Price history…</Button>
    </div>
    <p role="status" class="text-sm text-muted-foreground">{{ copied }}</p>
    <DialogShell v-model:open="historyOpen" title="Price history" description="ACME, in USD">
      <div class="flex items-center justify-between">
        <span class="text-sm">24 prices</span>
        <IconButton label="Copy all prices" size="icon-sm" @click="copied = 'Copied (not really).'">
          <Copy />
        </IconButton>
      </div>
      <ul class="flex flex-col gap-1 text-sm tabular-nums">
        <li v-for="row in HISTORY" :key="row.date" class="flex justify-between border-b border-border py-1">
          <span>{{ row.date }}</span
          ><span>{{ row.price }} USD</span>
        </li>
      </ul>
    </DialogShell>
  </section>
</template>
