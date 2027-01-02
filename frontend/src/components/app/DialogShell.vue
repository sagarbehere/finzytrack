<script setup lang="ts">
// The one shell for form and content dialogs (ADR-0035; L9-03, L9-04; S0197): the vendored dialog drawn as the
// approved `?` list is (the card surface), with the title, an optional description, the content and an optional footer.
// Every close request (Esc, an outside click, the close button, the footer's `close`) takes one path, `requestClose`:
// while `busy` it is ignored; while `dirty` it asks "Discard unsaved changes?" through `useConfirm` (Cancel focused)
// and closes only on Discard, so a typed draft is never dropped by a stray key or click; otherwise it closes. One
// question at a time: a close request while it asks does nothing (BL-0350). Focus starts on the first focusable element
// inside, stays inside while open, and goes back to the opener on close (Reka's dialog). The guard of a route leave, a
// reload or a tab switch is `useUnsavedGuard`'s (S0202), which asks the same question; this shell registers `open &&
// dirty` there, so an open dialog with unsaved input also counts for a reload, a route leave, a tab switch and a
// workspace switch. A press on a toast is not an outside click (S0198, D6i), and the toasts' timers wait while it is open. Content taller than the window scrolls in the body
// (the header and footer stay); the dialog's popup layer sits outside that scroller (L9.M-6, S0200), so a tooltip in
// the dialog stays in the dialog and is not clipped. A body that scrolls and holds nothing focusable (the `?` list on a
// short window) is itself a Tab stop, named by the title, so the keyboard can scroll it (WCAG 2.1.1; axe's
// `scrollable-region-focusable`); a body with fields is scrolled by tabbing through them, and focus still starts on the
// first field. A dialog to read (`startOnLast`) starts on its footer's last button, its Close (S0207). A dialog may name
// where focus starts (`initialFocus`, S0264: ProposalReview's transaction table, so a reflex Enter saves nothing); when it
// gives no element, the first focusable element takes it as before.
import { useResizeObserver } from '@vueuse/core'
import { computed, ref, useTemplateRef, watch } from 'vue'

import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/dialog'
import { keepOpenForToasts, useModalPresence } from './modalPresence'
import PopupLayer from './PopupLayer.vue'
import { DISCARD_CHANGES, useConfirm } from './useConfirm'
import { useUnsavedGuard } from './useUnsavedGuard'

const props = defineProps<{
  title: string
  description?: string
  /** The dialog holds input the user has not saved: a close asks first. */
  dirty?: boolean
  /** The dialog is working (a save in flight): a close request is ignored. */
  busy?: boolean
  /** The wider frame (the `?` list's); `table`, wider still on a wide window, for a dialog around a table to read
   * whole (the save and undo review, S1027: the UX red team's UX-7). */
  wide?: boolean | 'table'
  /** Focus starts on the footer's last button (a dialog to read: its Close), not on the first focusable element
   * (S0207: the ledger errors, the owner's pick P1a). */
  startOnLast?: boolean
  /** Where focus starts (S0264), read when the dialog opens; null: the default (the first focusable element). */
  initialFocus?: () => HTMLElement | null
  /** Where focus goes when it closes (S2538), for a dialog whose opener is gone by then (a menu's item); null: the
   * opener. */
  returnFocus?: () => HTMLElement | null
}>()
const open = defineModel<boolean>('open', { default: false })
const slots = defineSlots<{ default?: () => unknown; footer?: (scope: { close: () => void }) => unknown }>()

const confirm = useConfirm()
useUnsavedGuard(computed(() => open.value && props.dirty))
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
  // A second request while the question is open asks nothing more and leaves the first question tied to the form, so
  // the caller's `open = false` still ends it (BL-0350).
  if (asking !== null) return
  const controller = new AbortController()
  asking = controller
  const yes = await confirm(DISCARD_CHANGES, { signal: controller.signal })
  if (asking === controller) asking = null
  if (yes) open.value = false
}

const body = useTemplateRef<HTMLElement>('body')
const inner = useTemplateRef<HTMLElement>('inner')
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])'
const scrollStop = ref(false)
useResizeObserver([body, inner], () => {
  const el = body.value
  scrollStop.value = el !== null && el.scrollHeight > el.clientHeight && el.querySelector(FOCUSABLE) === null
})
const bodyAttrs = computed((): Record<string, unknown> =>
  scrollStop.value ? { tabindex: 0, role: 'region', 'aria-label': props.title } : {},
)

// With no description, `aria-describedby` is left off (Reka's advice), so Reka does not warn (S0197 verifier V5).
const NO_DESCRIPTION: Record<string, unknown> = { 'aria-describedby': undefined }

/** Reka's first focus: with `startOnLast`, the footer's last button takes it instead. */
function openAutoFocus(event: Event): void {
  const start = props.initialFocus?.() ?? null
  if (start !== null) {
    event.preventDefault()
    start.focus()
    return
  }
  if (!props.startOnLast) return
  const last = [
    ...(body.value?.parentElement?.querySelectorAll<HTMLElement>('[data-slot="dialog-footer"] button') ?? []),
  ].at(-1)
  if (last === undefined) return
  event.preventDefault()
  last.focus()
}

function closeAutoFocus(event: Event): void {
  const to = props.returnFocus?.() ?? null
  if (to === null) return
  event.preventDefault()
  to.focus()
}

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
      class="bg-card flex max-h-[calc(100dvh-2rem)] flex-col gap-4"
      :class="props.wide === 'table' ? 'sm:max-w-3xl lg:max-w-5xl' : props.wide ? 'sm:max-w-3xl' : 'sm:max-w-lg'"
      :aria-busy="props.busy ? 'true' : undefined"
      v-bind="props.description ? {} : NO_DESCRIPTION"
      @interact-outside="keepOpenForToasts"
      @open-auto-focus="openAutoFocus"
      @close-auto-focus="closeAutoFocus"
    >
      <PopupLayer>
        <DialogHeader>
          <DialogTitle>{{ props.title }}</DialogTitle>
          <DialogDescription v-if="props.description">{{ props.description }}</DialogDescription>
        </DialogHeader>
        <div ref="body" data-slot="ft-dialog-body" class="-m-1 min-h-0 flex-1 overflow-y-auto p-1" v-bind="bodyAttrs">
          <div ref="inner" class="flex flex-col gap-4">
            <slot />
          </div>
        </div>
        <DialogFooter v-if="slots.footer">
          <slot name="footer" :close="close" />
        </DialogFooter>
      </PopupLayer>
    </DialogContent>
  </Dialog>
</template>
