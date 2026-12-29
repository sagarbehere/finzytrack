<script setup lang="ts">
// The Flag cell's editor (S1055, A-transactions TS15; Part A "Flag: one character, checked against Beancount's flags",
// S.9; board 3's one-character box). As the plain text editor (`table/CellEditor.vue`: its start, its exits, a press
// elsewhere keeps), but an exit keeps only a flag Beancount reads (`domain/flags.ts`, the engine's set): any other text
// stays in the box, marked, with one line saying what a flag is, and the edit goes on. A press elsewhere with such text
// keeps nothing (the cell is unchanged). Esc cancels, as everywhere.
import { onMounted, ref, useId, useTemplateRef } from 'vue'

import { flagRefusal } from '../../../domain/flags'
import { useEditorExit } from '../table/editorKeys'
import type { EditorExit } from '../table/gridKeys'

const props = defineProps<{
  start: string
  selectAll: boolean
  label: string
  /** The cell's value when the edit began: what a press elsewhere with a refused flag leaves. */
  original: string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const input = useTemplateRef<HTMLInputElement>('input')
const exitOf = useEditorExit()
const refused = ref<string | null>(null)
const id = useId()
let ended = false
function end(how: EditorExit | 'blur', value: string): void {
  if (ended) return
  ended = true
  props.done(how, value)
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
  const how = exitOf(e)
  const el = input.value
  if (how === null || el === null) return
  e.preventDefault()
  if (how !== 'cancel') {
    refused.value = flagRefusal(el.value)
    if (refused.value !== null) return
  }
  end(how, el.value)
}
function onInput(): void {
  refused.value = null
}
function onBlur(): void {
  if (!document.hasFocus() || input.value === null) return
  const text = input.value.value
  end('blur', flagRefusal(text) === null ? text : props.original)
}
</script>

<template>
  <span class="relative block">
    <input
      ref="input"
      type="text"
      :aria-label="props.label"
      :aria-invalid="refused !== null ? 'true' : undefined"
      :aria-describedby="refused !== null ? `${id}-refused` : undefined"
      autocomplete="off"
      spellcheck="false"
      class="border-primary bg-card ring-primary/20 text-foreground -mx-2 -my-1 box-border w-[calc(100%+1rem)] rounded-md border px-2 py-1 text-center ring-3 outline-none aria-invalid:border-destructive"
      @keydown="onKeydown"
      @input="onInput"
      @blur="onBlur"
    />
    <span
      v-if="refused !== null"
      :id="`${id}-refused`"
      role="alert"
      class="text-destructive bg-popover absolute top-full left-0 z-20 mt-1 w-max max-w-64 rounded-md border px-2 py-1 text-xs shadow-md"
      >{{ refused }}</span
    >
  </span>
</template>
