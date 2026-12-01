<script setup lang="ts">
// The one shell for form and content dialogs (ADR-0035; L9-03, L9-04; S0197): the vendored dialog drawn as the
// approved `?` list is (the card surface), with the title, an optional description, the content and an optional footer.
// Every close request (Esc, an outside click, the close button, the footer's `close`) takes one path, `requestClose`:
// while `busy` it is ignored; while `dirty` it asks "Discard unsaved changes?" through `useConfirm` (Cancel focused)
// and closes only on Discard, so a typed draft is never dropped by a stray key or click; otherwise it closes. One
// question at a time: a close request while it asks does nothing (useConfirm answers a second question false). Focus starts on the first focusable element inside,
// stays inside while open, and goes back to the opener on close (Reka's dialog). The guard of a route leave, a reload
// or a tab switch is `useUnsavedGuard`'s (batch 4), which asks the same question. A press on a toast is not an outside
// click (S0198, D6i), and the toasts' timers wait while it is open.
import { watch } from 'vue'

import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/dialog'
import { keepOpenForToasts, useModalPresence } from './modalPresence'
import { DISCARD_CHANGES, useConfirm } from './useConfirm'

const props = defineProps<{
  title: string
  description?: string
  /** The dialog holds input the user has not saved: a close asks first. */
  dirty?: boolean
  /** The dialog is working (a save in flight): a close request is ignored. */
  busy?: boolean
  /** The wider frame (the `?` list's). */
  wide?: boolean
}>()
const open = defineModel<boolean>('open', { default: false })
const slots = defineSlots<{ default?: () => unknown; footer?: (scope: { close: () => void }) => unknown }>()

const confirm = useConfirm()
// While open, the toasts' timers wait (S0198, D6i); a press on a toast is not a close request.
useModalPresence(open)
/** Ends the discard question when the caller closes the form under it (a save finished, a server event; S0197
 * verifier V3), so no question stays on screen with no form behind it. */
let asking: AbortController | null = null
watch(open, (now) => {
  if (!now) asking?.abort()
})

async function requestClose(): Promise<void> {
  if (props.busy) return
  if (!props.dirty) {
    open.value = false
    return
  }
  // A second request while the question is open asks nothing more: useConfirm answers it false at once.
  const controller = new AbortController()
  asking = controller
  const yes = await confirm(DISCARD_CHANGES, { signal: controller.signal })
  if (asking === controller) asking = null
  if (yes) open.value = false
}

// With no description, `aria-describedby` is left off (Reka's advice), so Reka does not warn (S0197 verifier V5).
const NO_DESCRIPTION: Record<string, unknown> = { 'aria-describedby': undefined }

function close(): void {
  void requestClose()
}

function setOpen(value: boolean): void {
  if (value) open.value = true
  else close()
}
</script>

<template>
  <Dialog :open="open" @update:open="setOpen">
    <DialogContent
      class="bg-card gap-4"
      :class="props.wide ? 'sm:max-w-3xl' : 'sm:max-w-lg'"
      :aria-busy="props.busy ? 'true' : undefined"
      v-bind="props.description ? {} : NO_DESCRIPTION"
      @interact-outside="keepOpenForToasts"
    >
      <DialogHeader>
        <DialogTitle>{{ props.title }}</DialogTitle>
        <DialogDescription v-if="props.description">{{ props.description }}</DialogDescription>
      </DialogHeader>
      <slot />
      <DialogFooter v-if="slots.footer">
        <slot name="footer" :close="close" />
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
