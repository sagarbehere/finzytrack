<script setup lang="ts">
// The open workspace's load-errors notice and its Show details dialog (CAP-NOTIFY-SERVER; S0207): one per open, as
// the shell mounts it keyed by the workspace, so a switch ends it (its notice withdrawn, its dialog gone) and the new
// workspace's starts afresh (INV-28). The notice itself is `notices/ledgerErrors.ts`'s.
import { useLedgerErrors } from '../notices/ledgerErrors'
import LedgerErrorsDialog from './LedgerErrorsDialog.vue'

const props = defineProps<{
  /** The open workspace's registry key. */
  ws: string
  /** Its name, for the dialog's title. */
  workspace: string
  copyKey: string
}>()
const errors = useLedgerErrors(props.ws)
</script>

<template>
  <LedgerErrorsDialog
    v-model:open="errors.detailsOpen.value"
    :errors="errors.data.value"
    :workspace="props.workspace"
    :copy-key="props.copyKey"
  />
</template>
