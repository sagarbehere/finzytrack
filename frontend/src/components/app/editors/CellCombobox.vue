<script setup lang="ts">
// A picker in a grid cell (S1055, A-transactions TS15; B.2.3 "Editors in cells": `account`, `commodity`; board 3's A
// and B: the typed text in the cell's box with ▾, the list under it with the match in bold, a badge and a mark per
// option, a footer line; conventions "Every dropdown filters as you type"; INV-15, INV-33). The WAI-ARIA combobox
// pattern with the box in the cell: the box keeps focus while the list is open under it, and names the highlighted
// option (`aria-activedescendant`) only while that option is drawn (the list is virtualized; BL-0506's lesson).
// - **Existing names only** (INV-15): the options come from the page (`choices`); the typed text filters them and is
//   never a value. The highlight is this component's own state, read and moved by `cellChoice.ts` (pure), never a
//   widget library's (the account field's Reka highlight needed four slices of fixes, S0245-S0302). The popup is a
//   plain element in the popup layer, placed under the box (above it when the window has no room below) and moved
//   with it on a scroll or resize; it is no dialog (S1055 round 1: Reka's Popover makes one, and an open dialog
//   silences the shell's ⌘K and ⌘/, which act over an open cell, R2-D1).
// - **Start:** by Enter or F2, the box holds the cell's value, selected, and the whole list shows, nothing highlighted;
//   by a typed character, that character and the list filtered by it, the first match highlighted; by ⌫ (R2-D27), an
//   empty box and the whole list.
// - **Keys:** typing filters and highlights the first match; ↑ ↓ move (from none: ↓ the first, ↑ the last); Home and
//   End the list's ends (as the account field, B.1.9); Enter, Tab, Shift+Tab and ⌘F keep the highlighted option, else
//   the value the cell held, and move as every editor does; typed text with no highlight (nothing matches) keeps the
//   editor open, its words saying why; Esc cancels. A press on an option keeps it, focus back on the cell. Leaving any
//   other way (a press elsewhere, ⌘K, ⌘/) keeps the held value: a highlight is not a pick (round 1, V2). Another
//   window taking focus does not end the edit. The highlight is held by name, so a list read again keeps it on the
//   same name, or clears it when that name is gone (round 1).
// - **States:** "Loading …" while the page's read runs; its failure with Try again (a pointer's way; the editor opened
//   again reads again, as the account field does).
import { ChevronDown } from '@lucide/vue'
import { useVirtualizer } from '@tanstack/vue-virtual'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, useTemplateRef, watch } from 'vue'

import { Button } from '../../ui/button'
import { usePopupLayer } from '../popupLayer'
import {
  CELL_TEXT_MAX,
  exitValue,
  filterOf,
  highlightAfterTyping,
  highlightIndex,
  matchParts,
  moveHighlight,
  type HighlightMove,
  type PickOption,
  TOO_LONG,
} from '../table/cellChoice'
import { useEditorExit } from '../table/editorKeys'
import type { EditorExit } from '../table/gridKeys'

const props = defineProps<{
  start: string
  selectAll: boolean
  /** The column's header: the box's name. */
  label: string
  /** The cell's value when the edit began: what an exit with no highlight keeps. */
  held: string
  /** The options for the text the list filters by (`''`: all of them). */
  choices: (filter: string) => readonly PickOption[]
  /** The page's read of the options. */
  status: 'loading' | 'error' | 'ready'
  /** What the list is called ("Accounts"), and its loading and failure words. */
  listLabel: string
  loadingText: string
  errorText: string
  retry: () => void
  /** The list's words when nothing matches the typed text, and when there is nothing to choose at all. */
  noMatch: (text: string) => string
  noneText: string
  /** The line under the list, given how many options are shown. */
  footer: (shown: number) => string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const input = useTemplateRef<HTMLInputElement>('input')
const scroller = useTemplateRef<HTMLElement>('scroller')
const exitOf = useEditorExit()
const uid = useId()
const layer = usePopupLayer()
const target = computed(() => layer?.value ?? null)

const text = ref(props.start)
const typed = ref(!props.selectAll && props.start !== '')
const filter = computed(() => filterOf({ text: text.value, typed: typed.value }))
// over the cap, the text is refused, never searched (IMP-0146)
const tooLong = computed(() => text.value.length > CELL_TEXT_MAX)
const shown = computed(() => (props.status === 'ready' && !tooLong.value ? props.choices(filter.value) : []))
const names = computed(() => shown.value.map((o) => o.name))
const highlightedName = ref<string | null>(null)
const highlight = computed(() => highlightIndex(names.value, highlightedName.value))
function setHighlight(at: number | null): void {
  highlightedName.value = at === null ? null : (names.value[at] ?? null)
}
setHighlight(typed.value ? highlightAfterTyping(shown.value.length, text.value) : null)

const virtualizer = useVirtualizer<HTMLElement, HTMLElement>(
  computed(() => ({
    count: shown.value.length,
    getScrollElement: () => scroller.value,
    estimateSize: () => 32,
    overscan: 8,
  })),
)
const drawn = computed(() => virtualizer.value.getVirtualItems())
const optionId = (i: number) => `${uid}-option-${String(i)}`
/** The box names the highlighted option only while it is drawn (BL-0506). */
const active = computed(() => {
  const h = highlight.value
  return h !== null && drawn.value.some((v) => v.index === h) ? optionId(h) : undefined
})

// the popup's place: under the box, or above it when the window has no room below (300 px list and its lines)
const anchor = useTemplateRef<HTMLElement>('anchor')
const place = ref<Record<string, string>>({})
const POPUP_ROOM = 360
function placePopup(): void {
  const r = anchor.value?.getBoundingClientRect()
  if (r === undefined) return
  const below = window.innerHeight - r.bottom >= POPUP_ROOM || r.top < POPUP_ROOM
  place.value = below
    ? { left: `${String(r.left)}px`, top: `${String(r.bottom + 4)}px` }
    : { left: `${String(r.left)}px`, bottom: `${String(window.innerHeight - r.top + 4)}px` }
}
onMounted(() => {
  placePopup()
  window.addEventListener('scroll', placePopup, true)
  window.addEventListener('resize', placePopup)
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', placePopup, true)
  window.removeEventListener('resize', placePopup)
})

let ended = false
function end(how: EditorExit | 'blur', value: string): void {
  if (ended) return
  ended = true
  props.done(how, value)
}
onMounted(() => {
  const el = input.value
  if (el === null) return
  el.value = text.value
  el.focus({ preventScroll: true })
  if (props.selectAll) el.select()
  else el.setSelectionRange(el.value.length, el.value.length)
  // the editor opened again after a failed read reads again (as the account field)
  if (props.status === 'error') props.retry()
})
// the options arrive after text was typed (a read that was running): the first match is highlighted
watch(
  () => props.status,
  (now, before) => {
    if (now === 'ready' && before !== 'ready' && typed.value)
      setHighlight(highlightAfterTyping(shown.value.length, text.value))
  },
)
watch(highlight, (h) => {
  if (h === null) return
  void nextTick(() => {
    virtualizer.value.scrollToIndex(h, { align: 'auto' })
  })
})

function onInput(): void {
  text.value = input.value?.value ?? ''
  typed.value = true
  setHighlight(highlightAfterTyping(shown.value.length, text.value))
  void nextTick(() => {
    virtualizer.value.scrollToOffset(0)
  })
}
/** A list key of the combobox pattern, or null. */
function listMove(e: KeyboardEvent): HighlightMove | null {
  // eslint-disable-next-line ft/keys-through-registry -- native: a combobox list's ↑ ↓ Home End take no modifier
  const plain = !(e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing)
  // eslint-disable-next-line ft/keys-through-registry -- native: a combobox list's ↑ ↓ Home End
  const key = plain ? e.key : ''
  return key === 'ArrowDown'
    ? 'down'
    : key === 'ArrowUp'
      ? 'up'
      : key === 'Home'
        ? 'home'
        : key === 'End'
          ? 'end'
          : null
}
function exitKeeps(): string | null {
  const v = exitValue({
    shown: names.value,
    highlight: highlight.value,
    held: props.held,
    text: text.value,
    typed: typed.value,
  })
  return 'keep' in v ? v.keep : null
}
function onKeydown(e: KeyboardEvent): void {
  const move = listMove(e)
  if (move !== null) {
    e.preventDefault()
    setHighlight(moveHighlight(highlight.value, move, shown.value.length))
    return
  }
  const how = exitOf(e)
  if (how === null) return
  e.preventDefault()
  if (how === 'cancel') {
    end('cancel', props.held)
    return
  }
  const keep = exitKeeps()
  if (keep !== null) end(how, keep)
}
function pick(i: number): void {
  const name = names.value[i]
  if (name !== undefined) end('keep', name)
}
function onBlur(): void {
  // another window took focus: the edit goes on; any other way out without a pick keeps the held value (V2)
  if (!document.hasFocus()) return
  end('blur', props.held)
}
</script>

<template>
  <span
    ref="anchor"
    class="border-primary bg-card ring-primary/20 -mx-2 -my-1 box-border flex w-[calc(100%+1rem)] items-center rounded-md border px-2 py-1 ring-3"
  >
    <input
      ref="input"
      type="text"
      role="combobox"
      aria-expanded="true"
      aria-autocomplete="list"
      :aria-controls="`${uid}-list`"
      :aria-activedescendant="active"
      :aria-label="props.label"
      :aria-describedby="`${uid}-footer`"
      autocomplete="off"
      spellcheck="false"
      class="text-foreground min-w-0 flex-1 bg-transparent outline-none"
      @input="onInput"
      @keydown="onKeydown"
      @blur="onBlur"
    />
    <ChevronDown aria-hidden="true" class="size-3.5 shrink-0 opacity-60" />
  </span>
  <Teleport :to="target ?? 'body'" :disabled="target === null">
    <div
      class="bg-popover text-popover-foreground fixed z-50 w-96 max-w-[calc(100vw-2rem)] overflow-hidden rounded-md border shadow-md"
      :style="place"
    >
      <p v-if="props.status === 'loading'" role="status" class="px-3 py-3 text-sm">{{ props.loadingText }}</p>
      <div v-else-if="props.status === 'error'" role="alert" class="flex flex-col items-start gap-2 px-3 py-3 text-sm">
        {{ props.errorText }}
        <!-- a pointer's way: the press keeps focus in the box; by keyboard, the editor opened again reads again -->
        <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- keeps focus in the box -->
        <span @mousedown.prevent>
          <Button variant="outline" size="sm" v-bind="{ tabindex: -1 }" @click="props.retry()">Try again</Button>
        </span>
      </div>
      <p v-else-if="shown.length === 0" role="status" class="px-3 py-3 text-sm">
        {{ tooLong ? TOO_LONG : filter === '' ? props.noneText : props.noMatch(text) }}
      </p>
      <div
        :id="`${uid}-list`"
        ref="scroller"
        role="listbox"
        :aria-label="props.listLabel"
        class="relative max-h-[300px] overflow-x-hidden overflow-y-auto p-1"
        :class="shown.length === 0 ? 'hidden' : ''"
      >
        <div class="relative w-full" :style="{ height: `${String(virtualizer.getTotalSize())}px` }">
          <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events -- the box's keys pick (Enter, Tab); a press keeps focus in the box -->
          <div
            v-for="item in drawn"
            :id="optionId(item.index)"
            :key="item.key as number"
            role="option"
            tabindex="-1"
            :aria-selected="highlight === item.index"
            class="absolute top-0 left-0 flex w-full cursor-default items-center gap-2 rounded-sm px-2 text-sm select-none"
            :class="highlight === item.index ? 'bg-accent text-accent-foreground' : ''"
            :style="{ height: `${String(item.size)}px`, transform: `translateY(${String(item.start)}px)` }"
            @mousedown.prevent
            @click="pick(item.index)"
          >
            <span class="min-w-0 flex-1 truncate" :title="shown[item.index]?.name"
              ><template v-for="(part, p) in matchParts(shown[item.index]?.name ?? '', filter)" :key="p"
                ><strong v-if="p === 1" class="font-semibold">{{ part }}</strong
                ><template v-else>{{ part }}</template></template
              ></span
            >
            <template v-if="shown[item.index]?.mark">
              <span class="sr-only">, </span>
              <span class="text-muted-foreground shrink-0 rounded border px-1 text-[11px] leading-4">{{
                shown[item.index]?.mark
              }}</span>
            </template>
            <template v-if="shown[item.index]?.badge">
              <span class="sr-only">, </span>
              <span class="bg-chip text-muted-foreground shrink-0 rounded px-1 text-[11px] leading-4">{{
                shown[item.index]?.badge
              }}</span>
            </template>
          </div>
        </div>
      </div>
      <p :id="`${uid}-footer`" class="text-muted-foreground border-t px-3 py-1.5 text-xs">
        {{ props.footer(shown.length) }}
      </p>
    </div>
  </Teleport>
</template>
