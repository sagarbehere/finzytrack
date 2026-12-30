<script setup lang="ts">
// The DataTable's column menu (S0225; A-transactions.md Part B, B.1.4 "Column menu"; board 2 of the approved mock-up;
// inventory 2.17-2.24, fixes S.6): a "Columns" button in the table's toolbar opens a menu (the vendored dropdown menu,
// not modal, in the popup layer, as the ⋯ menu) titled "Columns": each column with its check (Space shows or hides it
// and the menu stays open, v0.3's 2.19), the columns that are always shown marked "always" (a plain item, so ↑/↓
// still reach it), ⌥↑/⌥↓ moving the focused column one place, the density pair when the table offers it, and "Reset
// this table" (which closes it). **The width stepper** (S1046, A-transactions R2-D33; replaces S0225's ⌥←/⌥→): each
// resizable column's item shows its width with − and +, and ← → on the item narrow or widen it by 16 px, never below
// its minimum (the keyboard path to the header grip; INV-33, R2-D26: never pointer-only). − and + are for a pointer or
// a touch: no controls of their own (a control nested in a menu item is no item a screen reader can trust: axe's
// nested-interactive), hidden from screen readers, who use ← → on the item (its name says the width); a press on them
// never shows or hides the column. The
// menu only asks; the table decides (its settings refuse what cannot change) and reads the result out. Focus stays on
// a moved column's item; Esc or a press outside closes the menu, and focus goes back to the button (Reka's).
import { ChevronDown } from '@lucide/vue'
import { DropdownMenuContent, DropdownMenuPortal } from 'reka-ui'
import { computed, nextTick, ref, useId } from 'vue'

import { Button } from '../../ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '../../ui/dropdown-menu'
import { KEYS } from '../keyActions'
import { actionFor, keysText } from '../keyGroups'
import { usePopupLayer } from '../popupLayer'
import type { Density } from './tableSettings'

export interface ColumnEntry {
  readonly id: string
  readonly header: string
  /** False: always shown ("always"). */
  readonly hideable: boolean
  readonly shown: boolean
  /** S1046 (R2-D33): the column's width in CSS px, or null when it cannot be resized (no stepper). */
  readonly width: number | null
}

const props = defineProps<{
  /** Every column the page gives, in the table's order. */
  entries: readonly ColumnEntry[]
  /** The density, or null when the table offers no density control. */
  density: Density | null
  apple: boolean
}>()
const emit = defineEmits<{
  toggle: [id: string]
  move: [id: string, delta: -1 | 1]
  resize: [id: string, delta: -1 | 1]
  density: [density: Density]
  reset: []
}>()

const open = ref(false)
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
const prefix = `${useId()}-col-`
const itemId = (id: string) => `${prefix}${encodeURIComponent(id)}`
const idOf = (el: Element | null): string | null => {
  const item = el?.closest(`[id^="${prefix}"]`)
  return item === null || item === undefined ? null : decodeURIComponent(item.id.slice(prefix.length))
}

const C = KEYS.columns
const reorderKeys = computed(() => `${keysText(C.move_up, props.apple)} ${keysText(C.move_down, props.apple)}`)
const hint = computed(
  () =>
    `↑↓ move · Space show/hide · ${keysText(C.move_up, props.apple)}↓ reorder · ${keysText(C.narrower, props.apple)}${keysText(C.wider, props.apple)} width`,
)
/** A press on a stepper's − or +: the width changes and the item's check does not (the press never reaches it). */
function step(e: Event, id: string, delta: -1 | 1): void {
  e.preventDefault()
  e.stopPropagation()
  emit('resize', id, delta)
}
const stop = (e: Event) => {
  e.stopPropagation()
}
/** Each of the column item's own keys (the key registry's) and the step it takes. */
const STEPS = [
  [C.move_up, 'move', -1],
  [C.move_down, 'move', 1],
  [C.narrower, 'resize', -1],
  [C.wider, 'resize', 1],
] as const

/** ⌥↑ ⌥↓ ← → on a column's item; every other key is the menu's (Reka's). */
function onKeydown(e: KeyboardEvent): void {
  const found = actionFor(
    e,
    STEPS.map(([a]) => a),
    props.apple,
  )
  const step = STEPS.find(([a]) => a === found)
  if (step === undefined) return
  const id = idOf(e.target instanceof Element ? e.target : null)
  if (id === null) return
  const [, kind, delta] = step
  e.preventDefault()
  e.stopPropagation()
  if (kind === 'move') {
    emit('move', id, delta)
    // the item moved with its column: focus stays on it (a moved element loses focus in some engines)
    void nextTick(() => {
      const el = document.getElementById(itemId(id))
      if (el !== null && document.activeElement !== el) el.focus({ preventScroll: true })
    })
  } else emit('resize', id, delta)
}
/** A press on a column's check: the table shows or hides it, and the menu stays open (2.19). */
function onToggle(e: Event, id: string): void {
  e.preventDefault()
  emit('toggle', id)
}
const keepOpen = (e: Event) => {
  e.preventDefault()
}
function onDensity(e: Event, d: Density): void {
  e.preventDefault()
  emit('density', d)
}
</script>

<template>
  <DropdownMenu v-model:open="open" :modal="false">
    <DropdownMenuTrigger as-child>
      <Button variant="outline" size="sm"
        >Columns<ChevronDown aria-hidden="true" class="text-muted-foreground"
      /></Button>
    </DropdownMenuTrigger>
    <DropdownMenuPortal v-bind="target === null ? { disabled: true } : { to: target }">
      <DropdownMenuContent
        data-slot="dropdown-menu-content"
        align="end"
        :side-offset="4"
        aria-label="Columns"
        class="bg-popover text-popover-foreground z-50 w-85 max-w-[calc(100vw-2rem)] overflow-x-hidden overflow-y-auto rounded-xl border p-2 shadow-md"
      >
        <DropdownMenuLabel class="pb-0 font-semibold">Columns</DropdownMenuLabel>
        <p class="text-muted-foreground px-2 pb-1.5 text-xs">Kept for this table in this workspace.</p>
        <!-- the columns' items: ⌥ keys are read here, before the menu's own keys -->
        <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: the keys come from the menu items inside it -->
        <div @keydown="onKeydown">
          <template v-for="e in props.entries" :key="e.id">
            <DropdownMenuCheckboxItem
              :id="itemId(e.id)"
              :model-value="e.hideable ? e.shown : true"
              class="group"
              @select="e.hideable ? onToggle($event, e.id) : keepOpen($event)"
            >
              {{ e.header }}
              <span class="ml-auto flex items-center gap-2">
                <!-- always shown: checked, and Space changes nothing; "always" is part of its name. Not disabled, so
                     ↑/↓ still reach it for ⌥↑/⌥↓ and ← → (Reka skips a disabled item and owns its aria-disabled) -->
                <span v-if="!e.hideable" class="text-muted-foreground text-xs">always</span>
                <span
                  v-else
                  aria-hidden="true"
                  class="text-muted-foreground hidden text-xs group-data-[highlighted]:inline"
                  >{{ reorderKeys }}</span
                >
                <span v-if="e.width !== null" class="flex items-center gap-1 text-xs">
                  <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -- pointer and touch only: the keys are ← → on the item, so no control is nested in it -->
                  <span
                    aria-hidden="true"
                    class="ft-step-narrower hover:bg-muted inline-flex size-5 cursor-pointer items-center justify-center rounded border leading-none"
                    @pointerdown="stop"
                    @pointerup="stop"
                    @click="step($event, e.id, -1)"
                    >−</span
                  >
                  <span class="ft-col-width text-muted-foreground w-8 text-center tabular-nums">{{ e.width }}</span
                  ><span class="sr-only">pixels</span>
                  <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -- pointer and touch only: the keys are ← → on the item, so no control is nested in it -->
                  <span
                    aria-hidden="true"
                    class="ft-step-wider hover:bg-muted inline-flex size-5 cursor-pointer items-center justify-center rounded border leading-none"
                    @pointerdown="stop"
                    @pointerup="stop"
                    @click="step($event, e.id, 1)"
                    >+</span
                  >
                </span>
              </span>
            </DropdownMenuCheckboxItem>
          </template>
        </div>
        <template v-if="props.density !== null">
          <DropdownMenuSeparator />
          <div class="flex items-center gap-2.5 px-2 py-1 text-sm">
            <span aria-hidden="true">Density</span>
            <DropdownMenuRadioGroup
              :model-value="props.density"
              aria-label="Density"
              class="bg-muted ml-auto inline-flex rounded-lg p-0.75"
            >
              <DropdownMenuRadioItem
                v-for="d in ['comfortable', 'compact'] as const"
                :key="d"
                :value="d"
                class="text-muted-foreground data-[state=checked]:bg-card data-[state=checked]:text-foreground data-[state=checked]:shadow-segment rounded-md px-2.25 py-1 text-[12.5px] font-medium"
                @select="onDensity($event, d)"
              >
                <template #indicator-icon><span /></template>
                {{ d === 'comfortable' ? 'Comfortable' : 'Compact' }}
              </DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
          </div>
        </template>
        <DropdownMenuSeparator />
        <DropdownMenuItem class="border-input mx-1 mt-1 w-fit border" @click="emit('reset')">
          Reset this table
        </DropdownMenuItem>
        <p class="text-muted-foreground px-2 pt-2 text-xs">{{ hint }}</p>
      </DropdownMenuContent>
    </DropdownMenuPortal>
  </DropdownMenu>
</template>
