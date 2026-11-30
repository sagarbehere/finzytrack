<script setup lang="ts">
// The gallery's dialogs (S0197): a destructive and a neutral question through `useConfirm` and the one `ConfirmHost`,
// and a `DialogShell` form whose close asks "Discard unsaved changes?" once a field is changed. The last answer is
// shown below the buttons. Every word and figure is invented (INV-23); nothing is saved.
import { computed, ref } from 'vue'

import ConfirmHost from '../../components/app/ConfirmHost.vue'
import DialogShell from '../../components/app/DialogShell.vue'
import { useConfirm } from '../../components/app/useConfirm'
import { Button } from '../../components/ui/button'
import { Input } from '../../components/ui/input'

const confirm = useConfirm()
const answer = ref('No question asked yet.')

async function askDelete(): Promise<void> {
  const yes = await confirm({
    title: 'Delete 3 transactions?',
    body: 'They are removed from the ledger file.',
    action: 'Delete',
    destructive: true,
  })
  answer.value = yes ? 'Answer: Delete.' : 'Answer: Cancel.'
}

async function askNeutral(): Promise<void> {
  const yes = await confirm({
    title: 'Mark 2 transactions as checked?',
    body: 'You can clear the mark later.',
    action: 'Mark as checked',
  })
  answer.value = yes ? 'Answer: Mark as checked.' : 'Answer: Cancel.'
}

const INITIAL = '12,000.00'
const formOpen = ref(false)
const amount = ref<string | number>(INITIAL)
const dirty = computed(() => String(amount.value) !== INITIAL)

function openForm(): void {
  amount.value = INITIAL
  formOpen.value = true
}

function save(): void {
  answer.value = `Saved (not really): ${String(amount.value)} INR a month.`
  formOpen.value = false
}
</script>

<template>
  <section aria-labelledby="g-dialogs" class="flex flex-col gap-3 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-dialogs" class="font-semibold">Dialogs</h3>
    <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" @click="askDelete">Delete 3 transactions…</Button>
      <Button variant="outline" @click="askNeutral">Mark as checked…</Button>
      <Button variant="outline" @click="openForm">Edit budget…</Button>
    </div>
    <p role="status" class="text-sm text-muted-foreground">{{ answer }}</p>
    <DialogShell v-model:open="formOpen" title="Edit budget" description="Groceries, every month" :dirty="dirty">
      <label for="g-budget-amount" class="flex flex-col gap-1.5 text-sm font-medium">
        Amount per month (INR)
        <Input id="g-budget-amount" v-model="amount" class="font-normal" />
      </label>
      <template #footer="{ close }">
        <Button variant="outline" @click="close">Cancel</Button>
        <Button @click="save">Save</Button>
      </template>
    </DialogShell>
    <ConfirmHost />
  </section>
</template>
