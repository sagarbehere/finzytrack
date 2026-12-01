<script setup lang="ts">
// The gallery's loading, empty and error states (S0203), the states of the batch 5 mock-up the owner picked on
// 2026-12-01 (E1a-E10a, "E3a plus a bar"), each on a small Accounts page: the loading look (skeleton rows, "Still
// working…" after 2 s), a re-read with "Updating…" and the bar, the empty state with Clear filter, a first read that
// fails (inline), a re-read that fails (the strip with the time), and the error dialog (folded, with Details, and a
// conflict's Reload). Reads are driven by hand (`specimenQuery`); every figure and id is invented (INV-23); nothing is
// copied but the invented summary. The gallery is its own app, so it mounts its own ErrorHost and gives the
// diagnostics port fixed facts.
import { nextTick, ref } from 'vue'

import { provideDiagnostics } from '../../components/app/diagnostics'
import ErrorHost from '../../components/app/ErrorHost.vue'
import type { ErrorFacts } from '../../components/app/errorFacts'
import { showErrorDialog } from '../../components/app/useErrorDialog'
import { Button } from '../../components/ui/button'
import { isApplePlatform } from '../../platform/os'
import { diagnosticsPort } from '../errors/diagnostics'
import { ENGINE_STOPPED, ROWS, specimenQuery } from './specimenQuery'
import StatePage from './StatePage.vue'

provideDiagnostics(
  diagnosticsPort(
    () => ({ appVersion: '0.4.0', page: 'Accounts', appPhase: 'APP_READY', workspaceOpen: true }),
    isApplePlatform(),
  ),
)

const loading = specimenQuery({ fetching: true })
loading.answers({ data: ROWS }, null)
loading.start()
const updating = specimenQuery({ data: ROWS, fetching: true })
updating.answers({ data: ROWS }, null)
const empty = specimenQuery({ data: [] })
const emptyFilter = ref('brokerage')
const failed = specimenQuery({ error: ENGINE_STOPPED })
failed.answers({ error: ENGINE_STOPPED }, 800)
const stale = specimenQuery({ data: ROWS, error: ENGINE_STOPPED })
stale.answers({ data: ROWS }, 800)

const emptyPage = ref<HTMLElement | null>(null)
async function clearFilter(): Promise<void> {
  emptyFilter.value = ''
  empty.answers({ data: ROWS }, 0)
  void empty.query.refetch()
  await nextTick()
  emptyPage.value?.querySelector<HTMLInputElement>('input[type="search"]')?.focus() // the keyboard map: focus to the filter
}

const INTERNAL: ErrorFacts = {
  code: 'INTERNAL',
  errorClass: 'internal',
  message: 'Something went wrong inside Finzytrack.',
  nextStep: 'Copy the diagnostics and report a problem.',
  dataSafe: false,
  retryable: false,
  correlationId: '7f3c9a1e-52b0-4c1d',
  status: 500,
}
const CONFLICT: ErrorFacts = {
  code: 'LEDGER_EXTERNALLY_CHANGED',
  errorClass: 'conflict',
  message: 'Your ledger changed after this preview, so Finzytrack did not save your change.',
  nextStep: 'Reload, then make your change again.',
  dataSafe: true,
  retryable: false,
  correlationId: '2b8d0c44-91e7-4a03',
  status: 409,
}
const status = ref('No dialog opened yet.')
const AT = 1_796_135_527_000
const openInternal = () => showErrorDialog(INTERNAL, { at: AT })
const openConflict = () =>
  showErrorDialog(CONFLICT, { at: AT, reload: () => (status.value = 'Reload pressed: the page would read again.') })
</script>

<template>
  <section aria-labelledby="g-states" class="bg-card shadow-card flex flex-col gap-4 rounded-xl p-5 md:col-span-2">
    <h3 id="g-states" class="font-semibold">Loading, empty and error states</h3>
    <div class="grid gap-4 xl:grid-cols-2">
      <div class="flex flex-col gap-2">
        <StatePage label="Loading" :query="loading.query" />
        <Button variant="outline" size="sm" class="self-start" @click="loading.start()">Read again</Button>
      </div>
      <StatePage label="Updating" :query="updating.query" />
      <div ref="emptyPage">
        <StatePage v-model:filter="emptyFilter" label="Empty" :query="empty.query" @clear="void clearFilter()" />
      </div>
      <StatePage label="First read failed" :query="failed.query" />
      <StatePage label="Update failed" :query="stale.query" />
      <section aria-labelledby="g-error-dialog" class="border-border flex flex-col gap-3 rounded-xl border p-4">
        <p id="g-error-dialog" class="text-muted-foreground text-xs font-semibold tracking-wide uppercase">
          Error dialog
        </p>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" @click="openInternal">Unexpected error</Button>
          <Button variant="outline" @click="openConflict">Conflict</Button>
        </div>
        <p role="status" class="text-muted-foreground text-sm">{{ status }}</p>
      </section>
    </div>
    <ErrorHost />
  </section>
</template>
