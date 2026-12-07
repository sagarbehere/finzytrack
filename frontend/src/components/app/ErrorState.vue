<script setup lang="ts">
// A read that failed with nothing to show (ADR-0035's ErrorState; L9-14, BL-0092's read side; S0203, the owner's
// pick E5a): in place of the table's card, the page's title and filters kept. The server's words: the message in bold
// heading, "Your ledger files are safe." only when the server said so (`dataSafe`), then the next step; Try again when
// the error is retryable (`busy` while a read runs: a press joins it), Copy diagnostics always (when the app gives the
// port). An alert: read aloud when it appears; it never takes focus (INV-33). S0252: a page's own next step (`action`:
// "Set aside damaged records…") is the primary button, before Copy diagnostics; a press emits `action`.
import { CircleAlert } from '@lucide/vue'
import { ref, useId } from 'vue'

import { Button } from '../ui/button'
import { useCopyDiagnostics } from './diagnostics'
import DiagnosticsText from './DiagnosticsText.vue'
import { DATA_SAFE, type ErrorFacts } from './errorFacts'

const props = defineProps<{
  error: ErrorFacts
  /** When it failed (ms since the epoch), for the diagnostics. */
  at: number | null
  busy?: boolean
  /** The page's own next step for this error, as the primary button (S0252). */
  action?: string | null
  /** The page's step is under way: its button waits (a press does nothing). */
  actionBusy?: boolean
}>()
const emit = defineEmits<{ retry: []; action: [] }>()

const diagnostics = useCopyDiagnostics(() => ({ facts: props.error, at: props.at }))
const retryButton = ref<InstanceType<typeof Button> | null>(null)
const id = useId()

defineExpose({
  /** Focus Try again (a press failed again; INV-33). */
  focusRetry(): void {
    const el = retryButton.value?.$el as HTMLElement | undefined
    el?.focus()
  },
})
</script>

<template>
  <div class="bg-card shadow-card flex gap-3 rounded-xl p-5">
    <CircleAlert class="text-destructive mt-0.5 size-5 shrink-0" aria-hidden="true" />
    <div class="flex min-w-0 flex-1 flex-col gap-3">
      <div role="alert">
        <p class="font-semibold">{{ props.error.message }}</p>
        <p v-if="props.error.dataSafe" class="mt-0.5">{{ DATA_SAFE }}</p>
        <p class="text-muted-foreground mt-0.5">{{ props.error.nextStep }}</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button
          v-if="props.error.retryable"
          ref="retryButton"
          :aria-busy="props.busy ? 'true' : 'false'"
          @click="emit('retry')"
          >Try again</Button
        >
        <Button
          v-if="props.action"
          :aria-busy="props.actionBusy ? 'true' : 'false'"
          @click="props.actionBusy ? undefined : emit('action')"
          >{{ props.action }}</Button
        >
        <Button v-if="diagnostics.text.value !== null" variant="outline" @click="void diagnostics.copy()">
          Copy diagnostics
        </Button>
      </div>
      <DiagnosticsText
        v-if="diagnostics.refused.value && diagnostics.text.value !== null"
        :id="id"
        :text="diagnostics.text.value"
        :copy-key="diagnostics.copyKey"
      />
    </div>
  </div>
</template>
