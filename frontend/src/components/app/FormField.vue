<script setup lang="ts">
// One labelled field (ADR-0035's `Field`, named FormField for vue/multi-word-component-names; L9-06; S0200; visual-
// language §9; the owner's picks F1a, F3a, F6a, F7a of 2026-12-01). The label above (14 px medium, around the control
// as the project's label rule asks: nesting and `for`; the vendored shadcn-vue `label` is not used, its copy fails that
// rule on its own), the control in the default slot, then the help line and, under it while one stands, the error (F1a:
// help stays). The control binds the slot's `attrs`: its `id` (the label's `for`), `aria-describedby` (the help, then
// the error), `aria-invalid` while an error shows, `aria-required` unless the field is optional, `readonly`/`disabled`,
// and the soft look of F7a (read-only: full-contrast text, still a Tab stop; disabled: muted text at full opacity, its
// reason given as help). An optional field says "(optional)" after its label (F3a); a required one has no mark. No live
// region: an error is read with its field when focus lands there, and a failed Save moves focus to the first one
// (`useFieldErrors`, F8a); an error that appears when the user leaves a field is read when the user comes back to it or
// presses Save. `leave` is emitted when focus leaves the field (the F2 check, `useFieldErrors.leave`). The id comes
// from the form (`useFieldErrors.id(name)`). The control is also named by the label's text alone (`aria-labelledby`,
// S1051): a control with a button inside (DateField's calendar button) would otherwise take that button's name into
// its own ("Date Choose a date for Date"), since the label holds the whole control. Focus moving into the control's
// own popup (an element with the id `<control id>-popup`, drawn elsewhere: DateField's calendar) does not leave the
// field (S1051 V4). Stated limit: when that popup is closed by a press elsewhere, focus leaves from the popup, outside
// this element, so no `leave` is emitted for that move; the field is checked at Save (F2).
import { computed } from 'vue'

const props = defineProps<{
  label: string
  /** The control's id (`useFieldErrors(...).id(name)`). */
  id: string
  help?: string | undefined
  error?: string | null
  optional?: boolean
  readonly?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ leave: [] }>()

const labelId = computed(() => `${props.id}-label`)
/** The id of the control's own popup, if it has one (DateField's calendar): focus there stays in the field. */
const popupId = computed(() => `${props.id}-popup`)
const helpId = computed(() => `${props.id}-help`)
const errorId = computed(() => `${props.id}-error`)
const hasError = computed(() => typeof props.error === 'string' && props.error !== '')

const SOFT = 'border-transparent bg-muted shadow-none dark:bg-muted'
const attrs = computed((): Record<string, unknown> => {
  const describedBy = [props.help ? helpId.value : null, hasError.value ? errorId.value : null].filter(Boolean)
  return {
    id: props.id,
    'aria-labelledby': labelId.value,
    'aria-describedby': describedBy.length > 0 ? describedBy.join(' ') : undefined,
    'aria-invalid': hasError.value ? 'true' : undefined,
    'aria-required': props.optional ? undefined : 'true',
    readonly: props.readonly ? true : undefined,
    disabled: props.disabled ? true : undefined,
    // font-normal: the control sits inside the label, whose text is medium weight
    class: props.disabled
      ? `font-normal ${SOFT} text-muted-foreground disabled:opacity-100`
      : props.readonly
        ? `font-normal ${SOFT} text-foreground`
        : 'font-normal',
  }
})

function onFocusout(event: FocusEvent): void {
  const next = event.relatedTarget
  if (next instanceof Node && (event.currentTarget as HTMLElement).contains(next)) return
  // focus went to the control's own popup (id `<control id>-popup`), drawn elsewhere in the page (DateField's
  // calendar; S1051 V4): the field is not left yet
  if (next instanceof Element && next.closest(`[id="${popupId.value}"]`) !== null) return
  emit('leave')
}
</script>

<template>
  <div data-slot="ft-field" class="flex flex-col gap-1.5" @focusout="onFocusout">
    <label :for="props.id" class="flex flex-col gap-1.5 text-sm font-medium">
      <span :id="labelId"
        >{{ props.label }}<span v-if="props.optional" class="text-muted-foreground font-normal"> (optional)</span></span
      >
      <slot :attrs="attrs" />
    </label>
    <p v-if="props.help" :id="helpId" class="text-muted-foreground text-sm">{{ props.help }}</p>
    <p v-if="hasError" :id="errorId" class="text-destructive text-sm">{{ props.error }}</p>
  </div>
</template>
