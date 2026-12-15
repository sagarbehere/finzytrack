<script setup lang="ts">
// The reconciliation marker in the Account cell (S0337, A-accounts UI1b; Part A §1 "The reconciliation marker", MR5,
// MR6, MR2-4, MR2-5; Flow 2; board 1): after the name and the paperclip, ✕ "Check fails" in the destructive colour with
// its word (on a collapsed parent "Check fails · Checking"), ✓ or ○ as a muted icon alone; colour is never the only
// signal (INV-18: the word or the icon's shape, and the accessible name). It is a small button that is no Tab stop
// (the table's one stop, INV-33). Its detail (`marker.ts`'s lines, a popover beside it) opens:
// - on a click or a tap on the marker (its press is not the row's: it does not open Transactions);
// - while its row has keyboard focus (Flow 2: "its detail, shown on focus"): focus stays on the row, so ↑ ↓ move on
//   and the detail follows; a pointer press on the row selects it and shows nothing (only a press on the marker
//   does). It closes when focus leaves the row, on Esc, or when another popup of the row opens (`view.ts`).
// Nothing appears on hover (MR2-4). The row's accessible name carries the marker's title and lines (the page's
// `rowName`), so a screen reader hears them on the row.
import { Check, Circle, X } from '@lucide/vue'
import {
  PopoverContent,
  PopoverPortal,
  PopoverRoot,
  PopoverTrigger,
  TooltipContent,
  TooltipPortal,
  TooltipRoot,
  TooltipTrigger,
} from 'reka-ui'
import { computed, inject, onBeforeUnmount, onMounted, useTemplateRef } from 'vue'

import { usePopupLayer } from '../../components/app/popupLayer'
import { lastInputWasKey, lastKeyWasEscape, watchInput } from './modality'
import type { AccountRow } from './tree'
import { ACCOUNTS_VIEW } from './view'

const props = defineProps<{ block: AccountRow }>()
watchInput()
const OUT_OF_TAB_ORDER = { tabindex: -1 }
const view = inject(ACCOUNTS_VIEW, null)
const marker = computed(() => view?.markers.value.get(props.block.name) ?? null)
const isOpen = (byFocus?: boolean) =>
  view?.open.value?.kind === 'marker' &&
  view.open.value.name === props.block.name &&
  (byFocus === undefined || view.open.value.byFocus === byFocus)
/** The press's popover (the tooltip shows the focus case). */
const open = computed({
  get: () => isOpen(false),
  set: (v: boolean) => {
    if (view === null) return
    if (v) view.open.value = { kind: 'marker', name: props.block.name, byFocus: false }
    else if (isOpen(false)) view.open.value = null
  },
})
/** Shown by keyboard focus: a tooltip, not a dialog, so the shell's keys (⌘1-⌘8, ?, ⌘K) still work while it shows
 * (an open dialog holds them, `app/shell/useShortcuts.ts`), and focus stays on the row. */
const byFocus = computed(() => isOpen(true))
const label = computed(() => {
  const m = marker.value
  if (m === null) return ''
  return m.below === null ? m.title : `${m.title} · ${m.below}`
})

// --- Keyboard focus on the row shows the detail (Flow 2) ---------------------------------------------------------------
const root = useTemplateRef<HTMLElement>('root')
let row: HTMLElement | null = null
function onRowFocus(e: FocusEvent): void {
  if (view === null || marker.value === null || !lastInputWasKey() || lastKeyWasEscape()) return
  // a popup of this row taking focus is not the row
  if (e.target instanceof Element && e.target.closest('[data-reka-popper-content-wrapper]') !== null) return
  if (view.open.value?.name === props.block.name) return
  view.open.value = { kind: 'marker', name: props.block.name, byFocus: true }
}
function onRowBlur(e: FocusEvent): void {
  const to = e.relatedTarget
  if (to instanceof Node && row?.contains(to) === true) return
  if (view !== null && isOpen(true)) view.open.value = null
}
onMounted(() => {
  row = root.value?.closest('tbody') ?? null
  row?.addEventListener('focusin', onRowFocus)
  row?.addEventListener('focusout', onRowBlur)
  // drawn on a row that already has focus (a read redrew it, ⌥J expanded its branch): show it as focus would
  const focused = row !== null && row.contains(document.activeElement)
  if (focused && lastInputWasKey() && !lastKeyWasEscape() && marker.value !== null && view?.open.value === null)
    view.open.value = { kind: 'marker', name: props.block.name, byFocus: true }
})
onBeforeUnmount(() => {
  row?.removeEventListener('focusin', onRowFocus)
  row?.removeEventListener('focusout', onRowBlur)
  if (isOpen() && view !== null) view.open.value = null
})

/** The tooltip asks to close (Esc, a press elsewhere, its trigger pressed): close it. It never opens it: only focus
 * on the row does, never a hover or the trigger's own focus. */
function onTooltip(v: boolean): void {
  if (!v && isOpen(true) && view !== null) view.open.value = null
}
const DETAIL = 'bg-popover text-popover-foreground z-50 w-96 rounded-xl border p-3 text-sm shadow-md'
/** Closed by Esc or a press on the marker again: focus goes back to the row (the marker is no Tab stop); closed by a
 * press elsewhere, or by focus moving on, focus stays where it went. */
function onCloseFocus(e: Event): void {
  e.preventDefault()
  const now = document.activeElement
  if (now !== null && now !== document.body && !now.closest('.ft-marker-detail, .ft-marker')) return
  view?.focusRow(props.block.name)
}

const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)
</script>

<template>
  <span ref="root" class="inline-flex">
    <!-- Shown by keyboard focus: a tooltip that never opens by itself (no hover, no delay: only `byFocus` opens it),
         so no dialog is open and the shell's keys still work; focus stays on the row. Opened by a press: a popover. -->
    <TooltipRoot
      v-if="marker !== null"
      :open="byFocus"
      :delay-duration="0"
      disable-hoverable-content
      @update:open="onTooltip"
    >
      <TooltipTrigger as-child>
        <span class="inline-flex">
          <PopoverRoot v-model:open="open">
            <PopoverTrigger
              v-bind="OUT_OF_TAB_ORDER"
              :aria-label="label"
              :class="[
                'ft-marker inline-flex cursor-pointer items-center gap-1 rounded text-[13px] whitespace-nowrap focus-visible:outline-2',
                marker.state === 'fails' ? 'text-destructive font-medium' : 'text-muted-foreground',
              ]"
              @click.stop
            >
              <X v-if="marker.state === 'fails'" aria-hidden="true" class="size-3.5" />
              <Check v-else-if="marker.state === 'reconciled'" aria-hidden="true" class="size-3.5" />
              <Circle v-else aria-hidden="true" class="size-3" />
              <span v-if="marker.state === 'fails'" aria-hidden="true">{{ label }}</span>
            </PopoverTrigger>
            <PopoverPortal v-bind="target === null ? { disabled: true } : { to: target }">
              <PopoverContent
                align="start"
                side="bottom"
                :side-offset="4"
                :aria-label="`${props.block.name}: ${marker.title}`"
                :class="['ft-marker-detail', DETAIL]"
                @close-auto-focus="onCloseFocus"
              >
                <p :class="['mb-1.5 font-semibold', marker.state === 'fails' ? 'text-destructive' : '']">
                  {{ marker.title }}
                </p>
                <p v-for="(line, i) in marker.lines" :key="i" class="mt-1 first:mt-0">{{ line }}</p>
              </PopoverContent>
            </PopoverPortal>
          </PopoverRoot>
        </span>
      </TooltipTrigger>
      <TooltipPortal v-bind="target === null ? { disabled: true } : { to: target }">
        <TooltipContent align="start" side="bottom" :side-offset="4" :class="['ft-marker-detail', DETAIL]">
          <p :class="['mb-1.5 font-semibold', marker.state === 'fails' ? 'text-destructive' : '']">
            {{ marker.title }}
          </p>
          <p v-for="(line, i) in marker.lines" :key="i" class="mt-1 first:mt-0">{{ line }}</p>
        </TooltipContent>
      </TooltipPortal>
    </TooltipRoot>
  </span>
</template>
