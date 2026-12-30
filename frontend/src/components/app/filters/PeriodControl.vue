<script setup lang="ts">
// The period control of the filter bar (S0227; S0314: board 1's look of the Accounts mock-up, A-accounts.md MR3,
// visual-language §8; one component and one look on every page with a period): "Period:", the segments All time, Year
// to date and This month (toggle buttons with `aria-pressed`, the chosen one on `card`; both "to date" periods end
// today, as v0.3's YTD and This Month: owner, 2026-12-05, "Up to today, as v0.3 (Recommended)"), then More ▾, a
// popover with Last month, Last quarter, Last year, Last 30 days, Last 90 days and "Last [N] days" with Go (↑/↓ move
// between its items, Esc closes it and focus returns to More); while one of More's periods is chosen, More shows its
// name (v0.3's `DatePresetSelector`). Then the From and To date boxes (`DateField`, BL-0360): they show the period's
// dates (empty on an open side: All time shows both empty); a date typed or picked in either makes a range with no
// segment pressed, an emptied box leaves that side open, and both empty is All time. A date that is not one, or a
// From after the To, is said in place under the boxes and changes nothing; the refused entry stays in its box, marked,
// until the user corrects it or the next change is applied or chosen (any segment, More, the other box, a link), when
// both boxes show the period in force again and the message goes (S0314 fix round 1, verifier V1). It only asks: the
// bar's `useFilters` holds the value.
import { ChevronDown } from '@lucide/vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref, useId, watch } from 'vue'

import type { CivilDate } from '../../../domain/brands'
import { compareDates, MAX_DAYS, periodRange, samePreset, type Period, type Preset } from '../../../domain/dates'
import { Button } from '../../ui/button'
import DateField from '../DateField.vue'
import { usePopupLayer } from '../popupLayer'
import { rovingIndex } from '../roving'
import { isTypingTarget } from '../typing'

const props = defineProps<{ period: Period; today: CivilDate }>()
const emit = defineEmits<{ change: [period: Period] }>()

const SEGMENTS: readonly { preset: Preset; label: string }[] = [
  { preset: 'all', label: 'All time' },
  { preset: 'ytd', label: 'Year to date' },
  { preset: 'mtd', label: 'This month' },
]
const MORE: readonly { preset: Preset; label: string }[] = [
  { preset: 'lastMonth', label: 'Last month' },
  { preset: 'lastQuarter', label: 'Last quarter' },
  { preset: 'lastYear', label: 'Last year' },
  { preset: { days: 30 }, label: 'Last 30 days' },
  { preset: { days: 90 }, label: 'Last 90 days' },
]

const chosen = computed((): Preset | null => ('preset' in props.period ? props.period.preset : null))
const isChosen = (p: Preset) => chosen.value !== null && samePreset(chosen.value, p)
/** The name of a chosen period of More's, or null. */
const moreChosen = computed((): string | null => {
  const c = chosen.value
  if (c === null || SEGMENTS.some((s) => samePreset(s.preset, c))) return null
  return (
    MORE.find((m) => samePreset(m.preset, c))?.label ?? (typeof c === 'object' ? `Last ${String(c.days)} days` : null)
  )
})
const range = computed(() => periodRange(props.period, props.today))

const open = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const days = ref('60')
const daysError = ref('')
const daysId = useId()

function choose(preset: Preset): void {
  open.value = false
  settle()
  emit('change', { preset })
}
function goDays(): void {
  const n = /^[0-9]{1,4}$/.test(days.value.trim()) ? Number(days.value.trim()) : 0
  if (n < 1 || n > MAX_DAYS) {
    daysError.value = `Write a number of days from 1 to ${String(MAX_DAYS)}.`
    return
  }
  daysError.value = ''
  choose({ days: n })
}
/** ↑/↓ between the popover's items (its buttons and the box), Home and End to the first and last, as in a menu. */
function onListKey(e: KeyboardEvent): void {
  const list = e.currentTarget instanceof HTMLElement ? e.currentTarget : null
  const items = [...(list?.querySelectorAll<HTMLElement>('button, input') ?? [])]
  const at = items.findIndex((el) => el === document.activeElement)
  // eslint-disable-next-line ft/keys-through-registry -- native: a menu list moves on ↑ ↓ Home End
  const to = rovingIndex(at, e.key, items.length, isTypingTarget(e.target))
  const next = to === null ? undefined : items[to]
  if (next === undefined) return
  e.preventDefault()
  next.focus()
}
const segment = (on: boolean) =>
  on ? 'bg-card text-foreground shadow-segment hover:bg-card' : 'text-muted-foreground hover:bg-transparent'

// --- The date boxes (S0314) ------------------------------------------------------------------------------------------
type Side = 'from' | 'to'
/** The message under the boxes, and the box it is about; empty when the boxes hold what is in force. */
const dateError = ref<{ side: Side; text: string } | null>(null)
const dateErrorId = useId()
/** Bumped on every change applied or chosen: each box shows the period in force again (DateField's `revision`). */
const revision = ref(0)
/** A change is applied or chosen: a refused entry and its message go, and the boxes show what is in force. */
function settle(): void {
  dateError.value = null
  revision.value += 1
}
// a period that changes by any way (a segment, More, a box, a link, Back) settles the boxes
watch(() => props.period, settle)
function onDate(side: Side, value: CivilDate | null): void {
  const now = range.value
  const next = { from: side === 'from' ? value : now.from, to: side === 'to' ? value : now.to }
  if (next.from !== null && next.to !== null && compareDates(next.from, next.to) > 0) {
    dateError.value = {
      side,
      text: side === 'from' ? 'From must be on or before To.' : 'To must be on or after From.',
    }
    return
  }
  settle()
  // the box shows what is in force already (Tab through it, or the same date again): nothing changes
  if (next.from === now.from && next.to === now.to) return
  emit('change', next.from === null && next.to === null ? { preset: 'all' } : { range: next })
}
function onInvalid(side: Side): void {
  dateError.value = { side, text: 'Write the date as YYYY-MM-DD, for example 2026-01-31.' }
}
</script>

<template>
  <div class="flex flex-wrap items-center gap-2">
    <span class="text-muted-foreground text-sm" aria-hidden="true">Period:</span>
    <!-- the segments wrap on a narrow window, so the page never scrolls sideways (visual-language §16, EP-31) -->
    <div role="group" aria-label="Period" class="bg-muted flex max-w-full flex-wrap rounded-lg p-0.75">
      <Button
        v-for="s in SEGMENTS"
        :key="s.label"
        variant="ghost"
        size="sm"
        :aria-pressed="isChosen(s.preset)"
        :class="segment(isChosen(s.preset))"
        @click="choose(s.preset)"
        >{{ s.label }}</Button
      >
      <PopoverRoot v-model:open="open">
        <PopoverTrigger as-child>
          <Button
            variant="ghost"
            size="sm"
            :aria-pressed="moreChosen !== null"
            :aria-label="moreChosen === null ? 'More periods' : `${moreChosen} (more periods)`"
            :class="segment(moreChosen !== null)"
            >{{ moreChosen ?? 'More' }}<ChevronDown aria-hidden="true" class="size-3.5"
          /></Button>
        </PopoverTrigger>
        <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
          <PopoverContent
            align="start"
            :side-offset="4"
            class="bg-popover text-popover-foreground z-50 w-60 rounded-xl border p-2 shadow-md"
          >
            <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: ↑/↓ between the items inside -->
            <div class="flex flex-col gap-0.5" @keydown="onListKey">
              <Button
                v-for="m in MORE"
                :key="m.label"
                variant="ghost"
                size="sm"
                class="justify-start"
                :aria-pressed="isChosen(m.preset)"
                :class="isChosen(m.preset) ? 'text-primary font-semibold' : ''"
                @click="choose(m.preset)"
                >{{ m.label }}</Button
              >
              <form class="flex items-center gap-1.5 border-t px-2 pt-2" @submit.prevent="goDays">
                <label :for="daysId" class="flex items-center gap-1.5 text-sm">
                  Last
                  <input
                    :id="daysId"
                    v-model="days"
                    inputmode="numeric"
                    autocomplete="off"
                    class="border-input bg-card focus-visible:border-ring focus-visible:ring-ring/50 aria-invalid:border-destructive h-8 w-16 rounded-md border text-center text-sm outline-none focus-visible:ring-3"
                    :aria-invalid="daysError !== ''"
                    :aria-describedby="daysError === '' ? undefined : `${daysId}-error`"
                  />
                  days
                </label>
                <Button type="submit" size="sm" class="ml-auto">Go</Button>
              </form>
              <p v-if="daysError !== ''" :id="`${daysId}-error`" role="alert" class="text-destructive px-2 text-xs">
                {{ daysError }}
              </p>
            </div>
          </PopoverContent>
        </PopoverPortal>
      </PopoverRoot>
    </div>
    <DateField
      label="From"
      :value="range.from"
      :today="props.today"
      :invalid="dateError?.side === 'from'"
      :described-by="dateError?.side === 'from' ? dateErrorId : null"
      :revision="revision"
      @commit="(v) => onDate('from', v)"
      @invalid="onInvalid('from')"
    />
    <DateField
      label="To"
      :value="range.to"
      :today="props.today"
      :invalid="dateError?.side === 'to'"
      :described-by="dateError?.side === 'to' ? dateErrorId : null"
      :revision="revision"
      @commit="(v) => onDate('to', v)"
      @invalid="onInvalid('to')"
    />
    <p v-if="dateError !== null" :id="dateErrorId" role="alert" class="text-destructive w-full text-xs">
      {{ dateError.text }}
    </p>
  </div>
</template>
