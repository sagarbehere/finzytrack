<script setup lang="ts">
// An icon-only button (ADR-0035's IconButton, L9-05): its name is required and never blank, and its shortcut, when it
// has one, is part of that name ("Go back (⌘[)") and shown in its tooltip beside the name, on hover and on keyboard
// focus (INV-33; visual-language §15). Every icon-only button in app code is this one: the lint refuses the vendored
// Button at an icon size outside components/ui and components/app (S0200). It can be another component's trigger
// (`<PopoverTrigger as-child>`): the trigger's attributes and listeners reach the button (`inheritAttrs: false`, bound
// on the button), and Reka finds the button as the trigger's element. The tooltip is drawn in the popup layer of the
// button's landmark or dialog (`popupLayer.ts`, L9.M-6), in place when there is none; its look is the vendored
// tooltip's (components/ui/tooltip).
import { TooltipArrow, TooltipContent, TooltipPortal } from 'reka-ui'
import { computed, useAttrs } from 'vue'

import { Button } from '../ui/button'
import { Kbd } from '../ui/kbd'
import { Tooltip, TooltipTrigger } from '../ui/tooltip'
import { usePopupLayer } from './popupLayer'

defineOptions({ inheritAttrs: false })

const props = defineProps<{
  label: string
  shortcut?: string
  disabled?: boolean
  size?: 'icon' | 'icon-sm'
  /** Not a Tab stop (`tabindex="-1"`): a button inside a component that is one stop (the DataTable's ⋯). Named for the
   * exception, since an absent boolean prop reads false. */
  outOfTabOrder?: boolean
  /** A press does not move focus (S1051 fix round 2, M2; DateField's calendar button): focus stays where it was until
   * what the button opens takes it. WebKit, the macOS window's engine, does not focus a button on a press, so focus
   * would otherwise leave for the page first (and a form field's leave check would run); Chromium would move it to the
   * button. Keyboard use is unchanged. */
  keepsFocus?: boolean
}>()
const emit = defineEmits<{ click: [] }>()

// A blank name is a nameless button to a screen reader; the type cannot refuse an empty string, so this does (L9-05):
// in development and the tests it throws; a shipped build logs it and keeps the page working with a stand-in name
// (S0200 verifier V8).
const BLANK = 'IconButton needs a label: an icon-only button must have a name'
if (props.label.trim() === '') {
  if (import.meta.env.DEV) throw new Error(BLANK)
  console.error(BLANK)
}
const attrs = useAttrs()
/** A press's default moves focus; `keepsFocus` keeps it where it is (the click still runs), and the caller's own
 * `mousedown` listener, if any, still runs after it (S1051 round 3). */
function keepFocus(e: MouseEvent): void {
  e.preventDefault()
  const own: unknown = attrs['onMousedown']
  for (const listener of Array.isArray(own) ? own : [own]) {
    if (typeof listener === 'function') (listener as (event: MouseEvent) => void)(e)
  }
}
const label = computed(() => (props.label.trim() === '' ? 'Unnamed button' : props.label))
const name = computed(() => (props.shortcut === undefined ? label.value : `${label.value} (${props.shortcut})`))
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <Button
        variant="ghost"
        :size="props.size ?? 'icon'"
        class="text-muted-foreground"
        v-bind="{
          ...$attrs,
          ...(props.outOfTabOrder ? { tabindex: -1 } : {}),
          ...(props.keepsFocus ? { onMousedown: keepFocus } : {}),
        }"
        :aria-label="name"
        :disabled="props.disabled"
        @click="emit('click')"
      >
        <slot />
      </Button>
    </TooltipTrigger>
    <TooltipPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <TooltipContent
        data-slot="ft-tooltip"
        :side-offset="4"
        class="bg-foreground text-background z-50 w-fit rounded-md px-3 py-1.5 text-xs text-balance"
      >
        {{ label }}
        <Kbd v-if="props.shortcut !== undefined" class="ml-1">{{ props.shortcut }}</Kbd>
        <TooltipArrow class="fill-foreground" />
      </TooltipContent>
    </TooltipPortal>
  </Tooltip>
</template>
