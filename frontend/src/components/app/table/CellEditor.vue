<script setup lang="ts">
// The DataTable's plain text editor (S0237; A-transactions.md Part B, B.1.5 "In an editor"; board 3's look): one
// `<input>` drawn in the edited cell. Started by Enter or F2 it holds the cell's text, selected; started by a typed
// character it holds that character with the caret after it. Its keys are its own (`editorKey`): Enter keeps the text
// and moves down, Tab and Shift+Tab keep it and move right or left, Esc cancels; every other key stays in the field
// (the table and the shell skip a key from a typing target). A press elsewhere keeps the text; a switch to another
// window does not end the edit (the field has focus again on return). The text is handed back as typed: never parsed.
// What was typed lives in the field only, so typing redraws no block (P3).
import { onMounted, useTemplateRef } from 'vue'

import { imeKey } from '../typing'
import { editorKey, type EditorExit } from './gridKeys'

const props = defineProps<{
  /** The text to start with: the cell's own text, or the character that started the edit. */
  start: string
  /** Select the whole text (an edit started by Enter or F2), else put the caret at the end. */
  selectAll: boolean
  /** The field's name for screen readers: the column's header. */
  label: string
  /** Called once when the edit ends: how, and the text left in the field. */
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const input = useTemplateRef<HTMLInputElement>('input')
let ended = false
function end(how: EditorExit | 'blur'): void {
  if (ended || input.value === null) return
  ended = true
  props.done(how, input.value.value)
}
onMounted(() => {
  const el = input.value
  if (el === null) return
  el.value = props.start
  el.focus({ preventScroll: true })
  if (props.selectAll) el.select()
  else el.setSelectionRange(el.value.length, el.value.length)
})
function onKeydown(e: KeyboardEvent): void {
  const how = editorKey({
    key: e.key,
    code: e.code,
    metaKey: e.metaKey,
    ctrlKey: e.ctrlKey,
    altKey: e.altKey,
    shiftKey: e.shiftKey,
    isComposing: e.isComposing || imeKey(e),
    inField: true,
  })
  if (how === null) return
  e.preventDefault()
  end(how)
}
function onBlur(): void {
  // Another window took focus: the field gets it back on return, so the edit goes on.
  if (!document.hasFocus()) return
  end('blur')
}
</script>

<template>
  <input
    ref="input"
    type="text"
    :aria-label="props.label"
    autocomplete="off"
    spellcheck="false"
    class="border-primary bg-card ring-primary/20 text-foreground -mx-2 -my-1 box-border w-[calc(100%+1rem)] rounded-md border px-2 py-1 ring-3 outline-none"
    @keydown="onKeydown"
    @blur="onBlur"
  />
</template>
