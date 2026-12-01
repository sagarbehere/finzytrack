<script setup lang="ts">
// The one place the error dialog is shown (BL-0352; S0203): mounted once in the app shell (and once in the dev
// gallery, a separate app), as ConfirmHost and ToastHost. A second host draws nothing until the first unmounts.
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'

import ErrorDialog from './ErrorDialog.vue'
import {
  claimErrorHost,
  closeErrorDialog,
  isShowingErrorHost,
  openDialogError,
  releaseErrorHost,
  type DialogError,
} from './useErrorDialog'

const id = Symbol('ErrorHost')
claimErrorHost(id)
const owner = computed(() => isShowingErrorHost(id))
onBeforeUnmount(() => {
  releaseErrorHost(id)
})

const error = computed(() => (owner.value ? openDialogError.value : null))
/** The words on screen: the last error's, kept while the dialog closes so it never shows empty. */
const shown = shallowRef<DialogError | null>(null)
watch(error, (e) => {
  if (e !== null) shown.value = e
})

function setOpen(open: boolean): void {
  if (!open) closeErrorDialog()
}
</script>

<template>
  <ErrorDialog v-if="owner" :open="error !== null" :error="shown" @update:open="setOpen" />
</template>
