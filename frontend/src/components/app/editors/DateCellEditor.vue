<script setup lang="ts">
// The Date cell's editor (S1073, A-transactions TS19b, BL-1155; Part A "Editing", "Date": "the own DateField (F4c,
// BL-0360): ISO text, typed or picked from a calendar that drops down from the calendar icon or Alt+↓ and closes on a
// pick"; B.2.3 "Editors in cells": `date`; board 3). DateField in the cell, with the cell editor's contract
// (`table/CellEditor.vue`): it starts with the cell's text selected (Enter, F2) or the typed character; Enter, Tab and
// Shift+Tab keep the text and move, Esc cancels, a press or focus elsewhere keeps the text; the text is handed back as
// typed, never parsed here (the page's `edits.ts` reads it, as the plain editor's). A pick or Today fills the box and
// the edit goes on (focus back in the box); Enter then keeps it. Keys and presses inside the calendar are the
// calendar's: only a key in the box is the editor's, and the calendar's popup (DateField's `<id>-popup`, drawn in the
// table's popup layer or in place) counts as inside the editor. "Today" is the app's (`useToday`, INV-07).
import { onBeforeUnmount, onMounted, useId, useTemplateRef } from 'vue'

import DateField from '../DateField.vue'
import { useToday } from '../filters/today'
import { useEditorExit } from '../table/editorKeys'
import type { EditorExit } from '../table/gridKeys'

const props = defineProps<{
  start: string
  selectAll: boolean
  label: string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const today = useToday()
const exitOf = useEditorExit()
const boxId = useId()
const wrap = useTemplateRef<HTMLElement>('wrap')
const field = useTemplateRef<{ focusBox(start: string, selectAll: boolean): void }>('field')
/** The box's text as the user left it: typed (`edit`), or a picked date (`commit`). */
let current = props.start
let ended = false
function end(how: EditorExit | 'blur'): void {
  if (ended) return
  ended = true
  props.done(how, current)
}
const box = () => document.getElementById(boxId)
/** Inside the editor: the box, its calendar button, or the calendar's popup wherever it is drawn. */
function inside(el: EventTarget | null): boolean {
  if (!(el instanceof Node)) return false
  return wrap.value?.contains(el) === true || document.getElementById(`${boxId}-popup`)?.contains(el) === true
}
function onKeydown(e: KeyboardEvent): void {
  if (e.target !== box()) return // the calendar's keys (an in-place popup bubbles through here) are its own
  const how = exitOf(e)
  if (how === null) return
  e.preventDefault()
  end(how)
}
// A press or a focus that lands outside the editor keeps the text (as the plain editor's blur); a switch to another
// window moves neither, so the edit goes on.
function onPointerDown(e: PointerEvent): void {
  if (!inside(e.target)) end('blur')
}
function onFocusIn(e: FocusEvent): void {
  if (!inside(e.target)) end('blur')
}
onMounted(() => {
  field.value?.focusBox(props.start, props.selectAll)
  document.addEventListener('pointerdown', onPointerDown, true)
  document.addEventListener('focusin', onFocusIn, true)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onPointerDown, true)
  document.removeEventListener('focusin', onFocusIn, true)
})
</script>

<template>
  <!-- eslint-disable-next-line vuejs-accessibility/no-static-element-interactions -- delegated: the box's exit keys -->
  <span ref="wrap" class="relative block" @keydown="onKeydown">
    <DateField
      :id="boxId"
      ref="field"
      :value="null"
      :label="props.label"
      :inline-label="false"
      :today="today()"
      :aria-label="props.label"
      class="border-primary ring-primary/20 -mx-2 -my-1 h-7 w-[calc(100%+1rem)] ring-3 shadow-none"
      @edit="(t: string) => (current = t)"
      @commit="(d) => (current = d ?? '')"
      @invalid="(t: string) => (current = t)"
    />
  </span>
</template>
