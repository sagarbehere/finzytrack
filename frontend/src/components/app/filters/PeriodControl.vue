<script setup lang="ts">
// The period control of the filter bar (S0227; A-transactions.md Part B, B.1.6; visual-language §8; boards `Main`,
// `Compact` and `Account` of the approved mock-up; inventory 7.13-7.15): segments All, Year to date, Month to date and
// Last 90 days (both "to date" periods end today, as v0.3's YTD and This Month: owner, 2026-12-05, "Up to today, as
// v0.3 (Recommended)")
// (toggle buttons with `aria-pressed`, the chosen one on `card`), then More ▾, a popover with Last month, Last quarter,
// Last year, Last 30 days and "Last [N] days" with Go (↑/↓ move between its items, Esc closes it and focus returns to
// More). While one of More's periods is chosen, More shows its name (v0.3's `DatePresetSelector`). The range beside it
// is the period's dates against today ("2026-11-01 – 2026-11-30", "All dates"); a link's own dates show only there
// (no segment is pressed). "Custom range…" waits for DateField (BL-0360). It only asks: the bar's `useFilters` holds the
// value.
import { ChevronDown } from '@lucide/vue'
import { PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger } from 'reka-ui'
import { computed, ref, useId } from 'vue'

import type { CivilDate } from '../../../domain/brands'
import { MAX_DAYS, periodRange, rangeText, samePreset, type Period, type Preset } from '../../../domain/dates'
import { Button } from '../../ui/button'
import { usePopupLayer } from '../popupLayer'

const props = defineProps<{ period: Period; today: CivilDate }>()
const emit = defineEmits<{ change: [period: Period] }>()

const SEGMENTS: readonly { preset: Preset; label: string }[] = [
  { preset: 'all', label: 'All' },
  { preset: 'ytd', label: 'Year to date' },
  { preset: 'mtd', label: 'Month to date' },
  { preset: { days: 90 }, label: 'Last 90 days' },
]
const MORE: readonly { preset: Preset; label: string }[] = [
  { preset: 'lastMonth', label: 'Last month' },
  { preset: 'lastQuarter', label: 'Last quarter' },
  { preset: 'lastYear', label: 'Last year' },
  { preset: { days: 30 }, label: 'Last 30 days' },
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
const range = computed(() => rangeText(periodRange(props.period, props.today)))

const open = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const days = ref('60')
const daysError = ref('')
const daysId = useId()

function choose(preset: Preset): void {
  open.value = false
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
/** ↑/↓ between the popover's items (its buttons and the box), as in a menu. */
function onListKey(e: KeyboardEvent): void {
  // eslint-disable-next-line ft/keys-through-registry -- native: a menu list moves on ↑ ↓
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
  const list = e.currentTarget instanceof HTMLElement ? e.currentTarget : null
  const items = [...(list?.querySelectorAll<HTMLElement>('button, input') ?? [])]
  const at = items.findIndex((el) => el === document.activeElement)
  // eslint-disable-next-line ft/keys-through-registry -- native: ↑ or ↓
  const next = items[(at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]
  if (next === undefined) return
  e.preventDefault()
  next.focus()
}
const segment = (on: boolean) =>
  on ? 'bg-card text-foreground shadow-segment hover:bg-card' : 'text-muted-foreground hover:bg-transparent'
</script>

<template>
  <div class="flex flex-wrap items-center gap-2">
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
    <span class="text-muted-foreground text-sm">{{ range }}</span>
  </div>
</template>
