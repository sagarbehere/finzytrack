<script setup lang="ts">
// The gallery's toasts (S0198), the states of the toasts canvas the owner approved on 2026-12-01: info, success, an
// error, an error with an action, a repeat (×N), five at once with "Dismiss all (5)", and a toast raised while a form
// dialog is open (a failed save). The gallery is its own app, so it mounts its own ToastHost and the toasts' key
// (⌥T / Alt+T) through the shell's keymap. Every word is invented (INV-23); nothing is saved or loaded.
import { ref } from 'vue'

import DialogShell from '../../components/app/DialogShell.vue'
import ToastHost from '../../components/app/ToastHost.vue'
import { focusToasts, showToast } from '../../components/app/useToasts'
import { Button } from '../../components/ui/button'
import { isApplePlatform } from '../../platform/os'
import { useShortcuts } from '../shell/useShortcuts'

const apple = isApplePlatform()
useShortcuts(apple, (action) => {
  if (action.kind === 'toasts') focusToasts()
})

const status = ref('No action pressed yet.')
const tryAgain = { label: 'Try again', run: () => (status.value = 'Tried again (not really).') }

const info = () => showToast({ tone: 'info', title: 'Diagnostics copied' })
const success = () => showToast({ tone: 'success', title: 'Prices updated', body: '12 prices for 30 Nov 2026.' })
const error = () => showToast({ tone: 'error', title: 'The ledger engine stopped', body: 'Open Finzytrack again.' })
const withAction = () =>
  showToast({
    tone: 'error',
    title: 'Could not load the accounts',
    body: 'The ledger engine stopped.',
    action: tryAgain,
  })
const repeat = () =>
  showToast({ tone: 'error', title: 'Could not load the accounts', body: 'The ledger engine stopped.' })
function fiveAtOnce(): void {
  for (const n of ['Groceries', 'Rent', 'Fuel', 'Salary', 'Dividends'])
    showToast({ tone: 'error', title: `Could not load ${n}` })
}

const formOpen = ref(false)
function overDialog(): void {
  formOpen.value = true
  // a save that failed while the form is open
  setTimeout(() => {
    showToast({
      tone: 'error',
      title: 'Could not save the budget',
      body: 'The ledger file changed outside Finzytrack.',
      action: tryAgain,
    })
  }, 300)
}
</script>

<template>
  <section aria-labelledby="g-toasts" class="flex flex-col gap-3 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-toasts" class="font-semibold">Toasts</h3>
    <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" @click="info">Info</Button>
      <Button variant="outline" @click="success">Success</Button>
      <Button variant="outline" @click="error">Error</Button>
      <Button variant="outline" @click="withAction">With an action</Button>
      <Button variant="outline" @click="repeat">Repeat</Button>
      <Button variant="outline" @click="fiveAtOnce">Five at once</Button>
      <Button variant="outline" @click="overDialog">Over a dialog…</Button>
    </div>
    <p role="status" class="text-sm text-muted-foreground">{{ status }}</p>
    <DialogShell v-model:open="formOpen" title="Edit budget" description="Groceries, every month">
      <p class="text-sm">A toast arrives while this dialog is open.</p>
      <template #footer="{ close }">
        <Button variant="outline" @click="close">Close</Button>
      </template>
    </DialogShell>
    <ToastHost :apple="apple" />
  </section>
</template>
