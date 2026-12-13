<script setup lang="ts">
// A date field (BL-0360's date half, S0314; visual-language §9 "Dates in fields (F4c)"; ADR-0023; INV-07): ISO text
// `YYYY-MM-DD`, as the tables show dates, so a date is never ambiguous and never in the computer's format; a calendar
// button beside it opens a calendar with Today. The field only asks: it reports a typed date when the user leaves the
// box or presses Enter (`commit`, null for an empty box), or the text when it is not a date (`invalid`); the page keeps
// the value and the message (PeriodControl's From and To; a form's FormField later). While the box is being edited
// its text is the user's. Otherwise it shows `value`, and shows it again whenever `value` or `revision` changes: a
// page bumps `revision` when it applies or chooses anything, so an entry it refused (left in the box, marked, so the
// user can correct it) never outlives the next change and the box always ends up showing what is in force
// (S0314 fix round 1, verifier V1).
// The calendar is Reka UI's Calendar parts styled here (ADR-0035: our own primitive over Reka; not the vendored
// shadcn-vue `calendar`, whose default reads the system clock and which brings a second copy, `native-select`). It
// opens on the value's month, else today's, with focus on that day (Reka's grid keys: arrows, PageUp/PageDown a
// month, Home/End the week, Enter picks); a pick or Today fills the box and returns focus to it; Esc closes with focus
// on the button. "Today" is the page's (`today`, from the app's clock and zone, INV-07); Reka's own today mark in the
// grid reads the system clock only for its `data-today` mark, which this field does not style: nothing seen or heard
// comes from it.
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
import { computed, ref, useId, useTemplateRef, watch } from 'vue'

import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { Button } from '../ui/button'
import IconButton from './IconButton.vue'
import { usePopupLayer } from './popupLayer'

const props = withDefaults(
  defineProps<{
    /** The date shown; null for an empty box. */
    value: CivilDate | null
    /** The field's name, drawn inside the box before the date ("From") and its accessible name. */
    label: string
    /** The app's today: the calendar's Today and its starting month when the box is empty. */
    today: CivilDate
    /** The page found the last entry wrong: the box is marked (`aria-invalid`, a red edge). */
    invalid?: boolean
    /** The id of the element that says why (the page's message), for `aria-describedby`. */
    describedBy?: string | null
    /** Bumped by the page whenever it applies or chooses something: the box shows `value` again (unless edited). */
    revision?: number
  }>(),
  { invalid: false, describedBy: null, revision: 0 },
)
const emit = defineEmits<{ commit: [value: CivilDate | null]; invalid: [text: string] }>()

const id = useId()
const input = useTemplateRef<HTMLInputElement>('input')
const text = ref(props.value ?? '')
/** The user changed the text since it last showed the value (a new value from the page waits until they leave). */
const editing = ref(false)
watch([() => props.value, () => props.revision], ([v]) => {
  if (!editing.value) text.value = v ?? ''
})

/** Reads the box: an empty box is null, an ISO date is that date; anything else is said to the page. Once per entry:
 * Enter and the `change` that a browser may send after it (Chromium does) report it once. */
function commit(): void {
  if (!editing.value) return
  editing.value = false
  const typed = text.value.trim()
  if (typed === '') {
    emit('commit', null)
    return
  }
  const date = parseCivilDate(typed)
  if (date === null) {
    emit('invalid', typed)
    return
  }
  text.value = date
  emit('commit', date)
}
function onKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: Enter in a one-line field submits it
  if (e.key !== 'Enter' || e.isComposing) return
  e.preventDefault()
  // Enter reports the box even when it was not edited (the page then sees the date in force: nothing changes)
  editing.value = true
  commit()
}

// --- The calendar ----------------------------------------------------------------------------------------------------
const open = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const calendarValue = computed((): DateValue | null => {
  const d = parseCivilDate(text.value.trim()) ?? props.value
  return d === null ? null : parseDate(d)
})
const placeholder = computed((): DateValue => calendarValue.value ?? parseDate(props.today))
function pick(date: CivilDate): void {
  open.value = false
  editing.value = false
  text.value = date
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
    class="border-input bg-card focus-within:border-ring focus-within:ring-ring/50 has-aria-invalid:border-destructive inline-flex h-8 items-center gap-1.5 rounded-md border pl-2.5 text-sm focus-within:ring-3"
  >
    <!-- the label holds the box (a press on "From" focuses it) and names it -->
    <label :for="id" class="flex items-center gap-1.5">
      <span class="text-muted-foreground">{{ props.label }}</span>
      <input
        :id="id"
        ref="input"
        v-model="text"
        inputmode="numeric"
        autocomplete="off"
        spellcheck="false"
        placeholder="YYYY-MM-DD"
        maxlength="10"
        class="placeholder:text-muted-foreground w-[10.5ch] bg-transparent tabular-nums outline-none"
        :aria-invalid="props.invalid ? 'true' : undefined"
        :aria-describedby="props.describedBy ?? undefined"
        @input="editing = true"
        @change="commit"
        @keydown="onKey"
      />
    </label>
    <PopoverRoot v-model:open="open">
      <PopoverTrigger as-child>
        <IconButton size="icon-sm" :label="`Choose a date for ${props.label}`" class="mr-0.5 size-6.5">
          <CalendarDays aria-hidden="true" />
        </IconButton>
      </PopoverTrigger>
      <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
        <PopoverContent
          align="end"
          :side-offset="4"
          class="bg-popover text-popover-foreground z-50 rounded-xl border p-3 shadow-md"
        >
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
          <div class="mt-2 flex justify-end border-t pt-2">
            <Button variant="ghost" size="sm" @click="pick(props.today)">Today</Button>
          </div>
        </PopoverContent>
      </PopoverPortal>
    </PopoverRoot>
  </div>
</template>
