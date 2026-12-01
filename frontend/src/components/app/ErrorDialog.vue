<script setup lang="ts">
// The error dialog (BL-0352; S0203, the owner's pick E8a on the batch 5 mock-up, 2026-12-01): an alert dialog for an
// error with no place on screen. The server's words: the message as the title ("×N" when it came again), "Your ledger
// files are safe." only when the server said so, the next step. A folded Details holds what Copy diagnostics copies
// (the code, the HTTP status and the correlation id among it; ARCHITECTURE.md §6.5 keeps codes in the details area,
// CAP-NOTIFY-ERRORS keeps the code). Buttons: Copy diagnostics, Reload (a conflict: the page's data read again), Close.
// Focus starts on Close, the safe button (INV-16); Tab order Details, Copy diagnostics, (Reload), Close; Esc and Close
// close it and give focus back to where it was (Reka). Nothing closes it by a timer. While open, the toasts' timers
// wait and a press on a toast keeps it open (S0198, D6i).
import { ChevronRight } from '@lucide/vue'
import { computed, ref, useId, watch } from 'vue'

import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/dialog'
import { useCopyDiagnostics } from './diagnostics'
import DiagnosticsText from './DiagnosticsText.vue'
import { DATA_SAFE } from './errorFacts'
import { keepOpenForToasts, useModalPresence } from './modalPresence'
import PopupLayer from './PopupLayer.vue'
import type { DialogError } from './useErrorDialog'

const props = defineProps<{ error: DialogError | null }>()
const open = defineModel<boolean>('open', { default: false })
useModalPresence(open)

const id = useId()
const details = ref(false)
const closeButton = ref<InstanceType<typeof Button> | null>(null)
const diagnostics = useCopyDiagnostics(() =>
  props.error === null ? null : { facts: props.error.facts, at: props.error.at },
)
// A new error starts folded.
watch(
  () => props.error?.facts,
  () => {
    details.value = false
  },
)
/** The data-safe sentence when the server said so, then the next step. */
const description = computed(() => {
  const facts = props.error?.facts
  if (facts === undefined) return ''
  return facts.dataSafe ? `${DATA_SAFE} ${facts.nextStep}` : facts.nextStep
})
const conflict = computed(() => props.error?.facts.errorClass === 'conflict' && props.error.reload !== null)

function onOpenFocus(e: Event): void {
  e.preventDefault()
  const el = closeButton.value?.$el as HTMLElement | undefined
  el?.focus()
}

function reload(): void {
  const run = props.error?.reload
  open.value = false
  run?.()
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent
      :show-close-button="false"
      class="bg-card gap-4 sm:max-w-md"
      v-bind="{ role: 'alertdialog' }"
      @open-auto-focus="onOpenFocus"
      @interact-outside="keepOpenForToasts"
    >
      <PopupLayer>
        <DialogHeader v-if="props.error">
          <DialogTitle>
            {{ props.error.facts.message }}
            <template v-if="props.error.count > 1">
              <span
                aria-hidden="true"
                class="bg-muted text-foreground ml-1 rounded-full px-1.5 py-0.5 align-middle text-xs font-semibold"
                >×{{ props.error.count }}</span
              >
              <span class="sr-only">{{ props.error.count }} times</span>
            </template>
          </DialogTitle>
          <DialogDescription>{{ description }}</DialogDescription>
        </DialogHeader>
        <div v-if="props.error && diagnostics.text.value !== null" class="flex flex-col gap-2 text-sm">
          <Button
            variant="ghost"
            size="sm"
            class="self-start"
            :aria-expanded="details ? 'true' : 'false'"
            :aria-controls="`${id}-details`"
            @click="details = !details"
          >
            <ChevronRight class="size-4 transition-transform" :class="details ? 'rotate-90' : ''" aria-hidden="true" />
            Details
          </Button>
          <pre
            v-show="details && !diagnostics.refused.value"
            :id="`${id}-details`"
            class="bg-muted rounded-md p-2.5 font-mono text-xs whitespace-pre-wrap"
            >{{ diagnostics.text.value }}</pre>
          <DiagnosticsText
            v-if="diagnostics.refused.value"
            :id="id"
            :text="diagnostics.text.value"
            :copy-key="diagnostics.copyKey"
          />
        </div>
        <DialogFooter>
          <Button v-if="diagnostics.text.value !== null" variant="outline" @click="void diagnostics.copy()">
            Copy diagnostics
          </Button>
          <Button v-if="conflict" variant="outline" @click="reload">Reload</Button>
          <Button ref="closeButton" @click="open = false">Close</Button>
        </DialogFooter>
      </PopupLayer>
    </DialogContent>
  </Dialog>
</template>
