<script setup lang="ts">
// Show details of the load-errors notice (CAP-NOTIFY-SERVER; S0207; the owner's pick P1a, 2026-12-02): a dialog
// listing the first errors (at most ERRORS_SHOWN) as "file:line" and the message, in a list that scrolls, with Copy
// and Close. Focus starts on Close (a dialog to read) and goes back to Show details when it closes (DialogShell).
// Copy puts the same lines on the clipboard and says "Errors copied"; when the system refuses, it says so and how to
// copy by hand, claiming nothing (as Copy diagnostics, S0203). Ledger text (file names, messages) is text only
// (INV-09). No Learn more (P2a; BL-0368).
import { computed } from 'vue'

import type { LedgerErrorsData } from '../../api/schemas'
import DialogShell from '../../components/app/DialogShell.vue'
import { showToast } from '../../components/app/useToasts'
import { Button } from '../../components/ui/button'
import { useClipboard } from '../../components/app/clipboard'
import { errorPlace, errorsText, loadErrorsSummary } from '../notices/ledgerErrors'

const props = defineProps<{
  errors: LedgerErrorsData | null
  /** The open workspace's name. */
  workspace: string
  /** The copy shortcut as the user presses it: "⌘C" or "Ctrl+C". */
  copyKey: string
}>()
const open = defineModel<boolean>('open', { default: false })

const listed = computed(() => props.errors?.errors ?? [])
const summary = computed(() =>
  props.errors === null ? '' : loadErrorsSummary(props.errors.total, props.errors.errors.length),
)

const copyText = useClipboard()
async function copy(): Promise<void> {
  if (await copyText(errorsText(listed.value))) showToast({ tone: 'info', title: 'Errors copied' })
  else
    showToast({
      tone: 'warning',
      title: 'Finzytrack could not copy the errors.',
      body: `Select the list and copy it with ${props.copyKey}.`,
    })
}
</script>

<template>
  <DialogShell
    v-model:open="open"
    :title="`Ledger errors in ${props.workspace}`"
    :description="summary"
    start-on-last
    wide
  >
    <ol class="flex flex-col text-sm">
      <li
        v-for="e in listed"
        :key="e.id"
        class="border-border grid gap-x-3 gap-y-0.5 border-t py-1.5 first:border-t-0 sm:grid-cols-[minmax(0,18rem)_1fr]"
      >
        <code v-if="errorPlace(e) !== null" class="text-muted-foreground font-mono text-xs [overflow-wrap:anywhere]">{{
          errorPlace(e)
        }}</code>
        <span class="[overflow-wrap:anywhere]" :class="errorPlace(e) === null ? 'sm:col-span-2' : ''">{{
          e.message
        }}</span>
      </li>
    </ol>
    <template #footer="{ close }">
      <Button variant="outline" @click="void copy()">Copy</Button>
      <Button @click="close()">Close</Button>
    </template>
  </DialogShell>
</template>
