<script setup lang="ts">
// One toast as the owner picked it (S0198, D3a and D7a on the toasts canvas, 2026-12-01): a neutral card with a
// coloured icon per tone, the title in bold with a "×N" pill when it repeated (read aloud as "N times"), the body, the
// action, then Dismiss, in that Tab order. vue-sonner draws it inside its list item (the stack, the live region);
// `isPaused` is vue-sonner's (the pointer over the stack); focus in the toasts is the host's to report. An error is also an alert, so it is announced at once.
// The second click of a double click is not a press (as in ConfirmDialog, S0197 V1).
// A press marks it read (CAP-NOTIFY-TOASTS, S0206; `entry.read`, once): a click anywhere in the card with the pointer,
// or its action or Dismiss, the two controls the keyboard reaches (the card itself is no Tab stop, so it adds no
// control of its own; the click is listened for on the card's root, as a capture, so the buttons' own handlers still
// run).
import { CircleCheck, CircleX, Info, TriangleAlert, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { Button } from '../ui/button'
import { dismissToast, pauseToast, toastEntries, type ToastEntry } from './useToasts'

const props = defineProps<{ entry: ToastEntry; isPaused?: boolean }>()
// vue-sonner passes its own close function; the store closes toasts, so it is taken and left unused.
defineEmits<{ closeToast: [] }>()

const ICONS = {
  info: { icon: Info, tone: 'text-primary' },
  success: { icon: CircleCheck, tone: 'text-success' },
  warning: { icon: TriangleAlert, tone: 'text-notice-warning-foreground' },
  error: { icon: CircleX, tone: 'text-destructive' },
} as const
const look = computed(() => ICONS[props.entry.tone])

watch(
  () => props.isPaused,
  (on) => {
    pauseToast(props.entry.id, 'pointer', on)
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  pauseToast(props.entry.id, 'pointer', false)
})

const root = ref<HTMLElement | null>(null)
const markRead = () => {
  props.entry.read()
}
onMounted(() => {
  root.value?.addEventListener('click', markRead, { capture: true })
})
onBeforeUnmount(() => {
  root.value?.removeEventListener('click', markRead, { capture: true })
})

/** The action runs once: a second press while the closing toast is still drawn (its animation) does nothing. */
function onAction(e: MouseEvent): void {
  if (e.detail > 1) return
  if (!toastEntries.value.some((t) => t.id === props.entry.id)) return
  const action = props.entry.action
  dismissToast(props.entry.id)
  action?.run()
}
</script>

<template>
  <div ref="root" class="bg-card text-foreground shadow-card flex w-(--width) gap-3 rounded-xl p-3.5 text-sm">
    <component :is="look.icon" class="mt-0.5 size-4 shrink-0" :class="look.tone" aria-hidden="true" />
    <div class="min-w-0 flex-1" :role="props.entry.tone === 'error' ? 'alert' : undefined">
      <p class="font-semibold">
        {{ props.entry.title }}
        <template v-if="props.entry.count > 1">
          <span
            aria-hidden="true"
            class="bg-muted text-foreground ml-1 rounded-full px-1.5 py-0.5 align-middle text-xs font-semibold"
            >×{{ props.entry.count }}</span
          >
          <span class="sr-only">{{ props.entry.count }} times</span>
        </template>
      </p>
      <p v-if="props.entry.body" class="text-muted-foreground mt-0.5">{{ props.entry.body }}</p>
      <Button v-if="props.entry.action" variant="outline" size="sm" class="mt-2" @click="onAction">
        {{ props.entry.action.label }}
      </Button>
    </div>
    <Button
      variant="ghost"
      size="icon"
      class="text-muted-foreground -mt-1 -mr-1 size-7 shrink-0"
      aria-label="Dismiss"
      @click="dismissToast(props.entry.id)"
    >
      <X class="size-4" aria-hidden="true" />
    </Button>
  </div>
</template>
