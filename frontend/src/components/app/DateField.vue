<script setup lang="ts">
// A date field (BL-0360's date half, S0314; visual-language §9 "Dates in fields (F4c)"; ADR-0023; INV-07): ISO text
// `YYYY-MM-DD`, as the tables show dates, so a date is never ambiguous and never in the computer's format; a calendar
// button beside it opens a calendar with Today. The field only asks: it reports a typed date when the user leaves the
// box or presses Enter (`commit`, null for an empty box), or the text when it is not a date (`invalid`); the page keeps
// the value and the message (PeriodControl's From and To; a form's FormField). The box owns its text: a new `value`
// replaces it only while the box shows what it last took from the page (S1051
// fix round 2), and `revision` always shows `value` again: a page bumps `revision` when it applies or chooses
// anything, so an entry it refused (left in the box, marked, so the user can correct it) never outlives the next
// change and the box always ends up showing what is in force (S0314 fix round 1, verifier V1).
// The calendar is Reka UI's Calendar parts styled here (ADR-0035: our own primitive over Reka; not the vendored
// shadcn-vue `calendar`, whose default reads the system clock and which brings a second copy, `native-select`). It
// opens on the value's month, else today's, with focus on that day (Reka's grid keys: arrows, PageUp/PageDown a
// month, Home/End the week, Enter picks); a pick or Today fills the box and returns focus to it; Esc closes with focus
// on the button. "Today" is the page's (`today`, from the app's clock and zone, INV-07); Reka's own today mark in the
// grid reads the system clock only for its `data-today` mark, which this field does not style: nothing seen or heard
// comes from it.
// S1051 (BL-0360; A-transactions.md "Editing", "Date", board 3): Alt+↓ in the box opens the calendar too (the WAI-ARIA
// combobox pattern's key, marked native), and Esc or a pick then returns focus to the box. In a `FormField`
// (`inline-label` false, the slot's `attrs` bound): the form's label above names the box, the field's id, description,
// marks, `readonly` and `disabled` go to the box (its look class to the frame), and `label` still names the calendar
// button. `edit` tells the page each text as typed (a form checks it live once its error shows, F2). Inside a form,
// Enter reports the box and is left to the form, whose Enter submits it (F9a). No `maxlength`: a browser cuts a pasted
// text silently (`2026-01-015` would become `2026-01-01`); a long text is refused like any text that is not a date.
// S1073 (BL-1155): the grid's Date cell editor (`editors/DateCellEditor.vue`) starts the box with `focusBox` and reads its
// exit keys from `boxKey` (each key pressed in the box, before the field reads it).
import { parseDate, type DateValue } from '@internationalized/date'
import { CalendarDays, ChevronLeft, ChevronRight } from '@lucide/vue'
import {
  CalendarCell,
  CalendarCellTrigger,
  CalendarGrid,
  CalendarGridBody,
  CalendarGridHead,
  CalendarGridRow,
  CalendarHeadCell,
  CalendarHeader,
  CalendarHeading,
  CalendarNext,
  CalendarPrev,
  CalendarRoot,
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger,
} from 'reka-ui'
import { cn } from 'cn'
import { computed, ref, useAttrs, useId, useTemplateRef, watch } from 'vue'

import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { Button } from '../ui/button'
import IconButton from './IconButton.vue'
import { usePopupLayer } from './popupLayer'

defineOptions({ inheritAttrs: false })

const props = withDefaults(
  defineProps<{
    /** The date shown; null for an empty box. */
    value: CivilDate | null
    /** The field's name: drawn inside the box before the date ("From") and its accessible name, unless `inlineLabel`
     * is false (a FormField's label names the box); it always names the calendar button. */
    label: string
    /** Draw `label` inside the box (the filter bar's look). False in a FormField, whose label is above. */
    inlineLabel?: boolean
    /** The app's today: the calendar's Today and its starting month when the box is empty. */
    today: CivilDate
    /** The page found the last entry wrong: the box is marked (`aria-invalid`, a red edge). */
    invalid?: boolean
    /** The id of the element that says why (the page's message), for `aria-describedby`. */
    describedBy?: string | null
    /** Bumped by the page whenever it applies or chooses something: the box shows `value` again, whatever it holds. */
    revision?: number
  }>(),
  { inlineLabel: true, invalid: false, describedBy: null, revision: 0 },
)
const emit = defineEmits<{
  commit: [value: CivilDate | null]
  invalid: [text: string]
  edit: [text: string]
  /** S1073: a key pressed in the box, before the field reads it (a cell's editor takes its exit keys from here). */
  boxKey: [e: KeyboardEvent]
}>()

const attrs = useAttrs()
const ownId = useId()
const id = computed(() => {
  const given = attrs['id']
  return typeof given === 'string' && given !== '' ? given : ownId
})
/** A FormField's look (read-only, disabled), merged over the frame's own. */
const lookClass = computed(() => (typeof attrs['class'] === 'string' ? attrs['class'] : undefined))
/** The box's attributes: a FormField's description, marks, `readonly` and `disabled`, merged with the page's. */
const boxAttrs = computed((): Record<string, unknown> => {
  const rest = Object.fromEntries(Object.entries(attrs).filter(([key]) => key !== 'class' && key !== 'id'))
  const described = [rest['aria-describedby'], props.describedBy].filter((v) => typeof v === 'string' && v !== '')
  return {
    ...rest,
    'aria-invalid':
      props.invalid || rest['aria-invalid'] === 'true' || rest['aria-invalid'] === true ? 'true' : undefined,
    'aria-describedby': described.length > 0 ? described.join(' ') : undefined,
  }
})
const locked = computed(() => attrs['disabled'] === true || attrs['readonly'] === true)
const input = useTemplateRef<HTMLInputElement>('input')
const text = ref(props.value ?? '')
// The box owns its text (S1051 fix round 2, as MoneyInput: one rule in place of two flags). `lastShown` is the text it
// last took from the page or wrote after a good read; the box is dirty while its text differs from it. A new value
// from the page replaces the text only when the box is clean, so a typed or refused entry is never wiped by it; a
// `revision` bump always replaces it. `lastRead` is the text last read, so Enter and the `change` a browser may send
// after it (Chromium does) read one entry once.
let lastShown = text.value
let lastRead = text.value
/** A date the box now shows as settled (the page's, or one read or picked): the text becomes clean. */
function show(date: CivilDate | null): void {
  text.value = date ?? ''
  lastShown = text.value
  lastRead = text.value
}
watch(
  () => props.value,
  (v) => {
    if (text.value === lastShown) show(v)
  },
)
watch(
  () => props.revision,
  () => {
    show(props.value)
  },
)

/** Reads the box: an empty box is null, an ISO date is that date; anything else is said to the page and kept. */
function read(): void {
  lastRead = text.value
  const typed = text.value.trim()
  if (typed === '') {
    show(null)
    emit('commit', null)
    return
  }
  const date = parseCivilDate(typed)
  if (date === null) {
    emit('invalid', typed)
    return
  }
  show(date)
  emit('commit', date)
}
/** S1073 (BL-1155, a cell's date editor): put `start` in the box as typed text (read like any typed text) and focus it,
 * the whole text selected or the caret at its end. */
function focusBox(start: string, selectAll: boolean): void {
  text.value = start
  const el = input.value
  if (el === null) return
  el.value = start
  el.focus({ preventScroll: true })
  if (selectAll) el.select()
  else el.setSelectionRange(start.length, start.length)
}
defineExpose({ focusBox })

/** The browser's `change` (on leaving the box with a changed text): read it, unless Enter already read this text. */
function onChange(): void {
  if (text.value !== lastRead) read()
}
function onInput(): void {
  emit('edit', text.value)
}
function onKey(e: KeyboardEvent): void {
  emit('boxKey', e)
  // eslint-disable-next-line ft/keys-through-registry -- native: a combobox's popup opens on Alt+↓ (WAI-ARIA combobox)
  if (e.key === 'ArrowDown' && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
    e.preventDefault()
    if (locked.value) return
    fromKey = true
    open.value = true
    return
  }
  // eslint-disable-next-line ft/keys-through-registry -- native: Enter in a one-line field submits it
  if (e.key !== 'Enter' || e.isComposing) return
  // in a form the form's own Enter submits it after this (F9a); alone, the field takes the key
  if (input.value?.form === null) e.preventDefault()
  // Enter reports the box even when it was not edited (the page then sees the date in force: nothing changes)
  read()
}

// --- The calendar ----------------------------------------------------------------------------------------------------
const open = ref(false)
/** Alt+↓ asked for the calendar; `fromBox`: the open calendar came from the box, so closing it returns focus to the
 * box, not the button. Set as the calendar opens; read once as it closes (Reka's close-auto-focus runs after the
 * `open` change). */
let fromKey = false
let fromBox = false
watch(open, (now) => {
  if (!now) return
  fromBox = fromKey
  fromKey = false
})
/** A pick or Today closed the calendar: focus goes back to the box, however the calendar was opened (S1073 round 1,
 * V2: by the mouse, the popover's own close would put it on the calendar button). */
let picked = false
function onCloseFocus(e: Event): void {
  if (!fromBox && !picked) return
  fromBox = false
  picked = false
  e.preventDefault()
  // only when focus went nowhere (Esc, a pick): a press elsewhere keeps the focus it gave
  requestAnimationFrame(() => {
    if (document.activeElement === null || document.activeElement === document.body) input.value?.focus()
  })
}
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const calendarValue = computed((): DateValue | null => {
  const d = parseCivilDate(text.value.trim()) ?? props.value
  return d === null ? null : parseDate(d)
})
const placeholder = computed((): DateValue => calendarValue.value ?? parseDate(props.today))
function pick(date: CivilDate): void {
  picked = true
  open.value = false
  show(date)
  emit('commit', date)
  // the popover gives focus back to its button as it closes; the box is where the user goes on
  requestAnimationFrame(() => input.value?.focus())
}
function onPick(value: DateValue | DateValue[] | undefined): void {
  const date = value === undefined || Array.isArray(value) ? null : parseCivilDate(value.toString())
  if (date !== null) pick(date)
}
</script>

<template>
  <div
    :class="
      cn(
        'border-input bg-card focus-within:border-ring focus-within:ring-ring/50 has-aria-invalid:border-destructive inline-flex h-8 items-center gap-1.5 rounded-md border pl-2.5 text-sm focus-within:ring-3',
        !props.inlineLabel && 'flex h-9 w-full shadow-xs',
        lookClass,
      )
    "
  >
    <!-- inline: the label holds the box (a press on "From" focuses it) and names it; in a FormField its label does -->
    <component
      :is="props.inlineLabel ? 'label' : 'div'"
      v-bind="props.inlineLabel ? { for: id } : {}"
      class="flex min-w-0 flex-1 items-center gap-1.5"
    >
      <span v-if="props.inlineLabel" class="text-muted-foreground">{{ props.label }}</span>
      <input
        :id="id"
        ref="input"
        v-model="text"
        v-bind="boxAttrs"
        inputmode="numeric"
        autocomplete="off"
        spellcheck="false"
        placeholder="YYYY-MM-DD"
        class="placeholder:text-muted-foreground w-[10.5ch] bg-transparent tabular-nums outline-none disabled:cursor-not-allowed"
        :class="!props.inlineLabel && 'flex-1'"
        @input="onInput"
        @change="onChange"
        @keydown="onKey"
      />
    </component>
    <PopoverRoot v-model:open="open">
      <PopoverTrigger as-child>
        <IconButton
          size="icon-sm"
          :label="`Choose a date for ${props.label}`"
          :disabled="locked"
          keeps-focus
          class="mr-0.5 size-6.5"
        >
          <CalendarDays aria-hidden="true" />
        </IconButton>
      </PopoverTrigger>
      <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
        <PopoverContent
          align="end"
          :side-offset="4"
          class="bg-popover text-popover-foreground z-50 rounded-xl border p-3 shadow-md"
          :aria-describedby="`${id}-calendar-help`"
          @close-auto-focus="onCloseFocus"
        >
          <!-- the field's own popup (`<id>-popup`): focus here does not leave its FormField (S1051 V4) -->
          <div :id="`${id}-popup`">
            <!-- board 3's help line and key hint (S1051 V5) -->
            <p :id="`${id}-calendar-help`" class="text-muted-foreground mb-2 max-w-[15rem] text-xs">
              Opens from the calendar icon or Alt+↓; closes when you pick. You can also just type the date.
            </p>
            <CalendarRoot
              v-slot="{ grid, weekDays }"
              :model-value="calendarValue"
              :placeholder="placeholder"
              :week-starts-on="1"
              locale="en"
              weekday-format="short"
              initial-focus
              fixed-weeks
              :calendar-label="`${props.label} date`"
              @update:model-value="onPick"
            >
              <CalendarHeader class="flex items-center justify-between pb-2">
                <CalendarPrev as-child>
                  <Button variant="ghost" size="icon-sm" aria-label="Previous month"
                    ><ChevronLeft aria-hidden="true"
                  /></Button>
                </CalendarPrev>
                <CalendarHeading class="text-sm font-medium" />
                <CalendarNext as-child>
                  <Button variant="ghost" size="icon-sm" aria-label="Next month"
                    ><ChevronRight aria-hidden="true"
                  /></Button>
                </CalendarNext>
              </CalendarHeader>
              <CalendarGrid v-for="month in grid" :key="month.value.toString()" class="border-collapse">
                <CalendarGridHead>
                  <CalendarGridRow class="flex">
                    <CalendarHeadCell
                      v-for="day in weekDays"
                      :key="day"
                      class="text-muted-foreground w-8 text-center text-xs font-normal"
                      >{{ day }}</CalendarHeadCell
                    >
                  </CalendarGridRow>
                </CalendarGridHead>
                <CalendarGridBody>
                  <CalendarGridRow v-for="(week, i) in month.rows" :key="i" class="mt-1 flex">
                    <CalendarCell v-for="day in week" :key="day.toString()" :date="day" class="p-0 text-center">
                      <CalendarCellTrigger
                        :day="day"
                        :month="month.value"
                        class="hover:bg-muted focus-visible:ring-ring/50 data-[outside-view]:text-muted-foreground data-[selected]:bg-primary data-[selected]:text-primary-foreground inline-flex size-8 items-center justify-center rounded-md text-sm tabular-nums outline-none focus-visible:ring-3"
                      />
                    </CalendarCell>
                  </CalendarGridRow>
                </CalendarGridBody>
              </CalendarGrid>
            </CalendarRoot>
            <div class="mt-2 flex items-center justify-between gap-2 border-t pt-2">
              <Button variant="ghost" size="sm" @click="pick(props.today)">Today</Button>
              <span class="text-muted-foreground text-xs">arrows · Enter</span>
            </div>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </div>
</template>
