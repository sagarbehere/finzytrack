<script setup lang="ts">
// A confirmation (S0195; the switch mock-up's Keyboard board, INV-33): the title and body are the caller's (a server
// text split after its first sentence), then the safe button and the action, in that Tab order. Focus starts on the
// safe button, never on the action (a delete or a quit never defaults); Esc is the safe button; closing gives focus
// back to what opened it (Reka's dialog). `strip`: a line above the body in the caller's words (a refused press).
// When the caller asks again while it is open (a new `asked`, or new words: the server answered with a new
// confirmation, whose words may be the same), focus goes back to the safe button, so a second press is always a new,
// deliberate one (S0195 round 1, V3). It is an alert dialog (WAI-ARIA: a dialog that asks for a decision; L9-01,
// S0197); the role is passed as an attribute object, which Reka's content puts after its own `dialog` (the type gate
// accepts no `role` named on a vendored component; S0195's `roving()` pattern). It gives its own popup layer (L9.M-6,
// S0200), so a popup inside it is never drawn outside the dialog.
import { computed, nextTick, ref, watch } from 'vue'

import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../ui/dialog'
import DestructiveButton from './DestructiveButton.vue'
import { keepOpenForToasts, useModalPresence } from './modalPresence'
import PopupLayer from './PopupLayer.vue'

const props = defineProps<{
  title: string
  body: string
  safe: string
  action: string
  destructive?: boolean
  strip?: { title: string; body: string | null } | null
  /** A new value asks again: focus back to the safe button. */
  asked?: number
  /** Where focus goes when it closes, read then; by default back to what opened it (S0202). */
  returnFocus?: (() => HTMLElement | null) | null
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ confirm: [] }>()
// While open, the toasts' timers wait; a press on a toast answers nothing (S0198, D6i).
useModalPresence(open)

// With no body there is no description: `aria-describedby` is left off (Reka's own advice), so no reader is pointed at
// a missing element and Reka does not warn (S0197 verifier V5).
const contentAttrs = computed((): Record<string, unknown> =>
  props.body ? { role: 'alertdialog' } : { role: 'alertdialog', 'aria-describedby': undefined },
)

/** The action's press. The second click of a double click (`detail` 2 or more) is not a new press: when the caller
 * asks a follow-up question at once, its action sits under the pointer and would take that click as a yes (S0197
 * verifier V1; Chromium and WebKit count a double click on the element that replaced the first one). A key press
 * clicks with `detail` 0; a held key is stopped by the re-focus on the safe button above. */
function onAction(e: MouseEvent): void {
  if (e.detail > 1) return
  emit('confirm')
}
const footer = ref<HTMLElement | null>(null)

function onCloseFocus(e: Event): void {
  const to = props.returnFocus?.() ?? null
  if (to === null) return
  e.preventDefault()
  to.focus()
}
watch(
  () => [props.title, props.body, props.asked] as const,
  () => {
    if (open.value) void nextTick(() => footer.value?.querySelector('button')?.focus())
  },
)
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent
      :show-close-button="false"
      class="bg-card gap-4 sm:max-w-md"
      v-bind="contentAttrs"
      @interact-outside="keepOpenForToasts"
      @close-auto-focus="onCloseFocus"
    >
      <PopupLayer>
        <DialogHeader>
          <DialogTitle>{{ props.title }}</DialogTitle>
          <p
            v-if="props.strip"
            role="alert"
            class="bg-notice-warning text-notice-warning-foreground rounded-md p-2 text-sm"
          >
            <strong class="font-semibold">{{ props.strip.title }}</strong>
            {{ props.strip.body }}
          </p>
          <DialogDescription v-if="props.body">{{ props.body }}</DialogDescription>
        </DialogHeader>
        <div ref="footer">
          <DialogFooter>
            <Button variant="outline" @click="open = false">{{ props.safe }}</Button>
            <DestructiveButton v-if="props.destructive" @click="onAction">{{ props.action }}</DestructiveButton>
            <Button v-else @click="onAction">{{ props.action }}</Button>
          </DialogFooter>
        </div>
      </PopupLayer>
    </DialogContent>
  </Dialog>
</template>
