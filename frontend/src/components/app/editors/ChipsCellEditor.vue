<script setup lang="ts">
// The Tags and links cell's editor (S1055, A-transactions TS15; Part A "Tags and links: chips; `#trip` or `^inv-12` then
// Space makes a chip; a word without `#` or `^` shows 'Start a tag with # or a link with ^.' instead of being dropped",
// 4.5; board 3: the chips with ×, the box after them, the refusal in red under them). The words are read by
// `domain/tagsLinks.ts`.
// - Started by Enter or F2: the cell's chips and an empty box. By a typed character: the chips and that character in the
//   box (the character adds to the chips: a chip is a word, so typing starts a word, never replaces the set). By ⌫
//   (R2-D27): no chips (the cell cleared), an empty box.
// - A white space in the box (Space, or a paste of several words) makes chips of the words before it; a refused word
//   and the words after it stay in the box with the reason. ⌫ in an empty box takes the last chip back into the box as
//   text, to change or remove it. A chip's × removes it (a pointer's way; the box keeps focus).
// - Enter, Tab and Shift+Tab (and ⌘F) first make chips of what is in the box; a refused word keeps the edit open. A press
//   elsewhere keeps the chips when the box holds nothing refused, else keeps nothing. Esc cancels.
// The value given back is the chips as the ledger writes them (`#trip ^inv-12`). The box takes at most
// `CELL_TEXT_MAX` characters (IMP-0146): longer text is refused whole, never cut.
import { X } from '@lucide/vue'
import { onMounted, ref, useId, useTemplateRef } from 'vue'

import { addWords, chipsOf, chipsText } from '../../../domain/tagsLinks'
import { CELL_TEXT_MAX, TOO_LONG } from '../table/cellChoice'
import { useEditorExit } from '../table/editorKeys'
import type { EditorExit } from '../table/gridKeys'

const props = defineProps<{
  start: string
  selectAll: boolean
  label: string
  /** The cell's value when the edit began (`#work ^exp-118`). */
  original: string
  done: (how: EditorExit | 'blur', value: string) => void
}>()

const input = useTemplateRef<HTMLInputElement>('input')
const exitOf = useEditorExit()
const id = useId()
// Enter or F2: the chips and an empty box; a typed character: the chips and the character; ⌫: nothing (R2-D27)
const chips = ref<string[]>(props.selectAll || props.start !== '' ? chipsOf(props.original) : [])
const refused = ref<string | null>(null)
let ended = false
function end(how: EditorExit | 'blur', value: string): void {
  if (ended) return
  ended = true
  props.done(how, value)
}
onMounted(() => {
  const el = input.value
  if (el === null) return
  el.value = props.selectAll ? '' : props.start
  el.focus({ preventScroll: true })
  el.setSelectionRange(el.value.length, el.value.length)
  if (/\s/.test(el.value)) take()
})
/** Makes chips of the box's words; false when a word is refused (it stays in the box with the reason). */
function take(): boolean {
  const el = input.value
  if (el === null) return false
  if (el.value.length > CELL_TEXT_MAX) {
    refused.value = TOO_LONG
    return false
  }
  const read = addWords(chips.value, el.value)
  chips.value = read.chips
  el.value = read.rest
  refused.value = read.refused
  return read.refused === null
}
function onInput(): void {
  const el = input.value
  if (el === null) return
  refused.value = null
  if (/\s/.test(el.value)) take()
}
function onKeydown(e: KeyboardEvent): void {
  const el = input.value
  if (el === null) return
  // eslint-disable-next-line ft/keys-through-registry -- native: ⌫ in an empty token field takes the last token back
  const back = e.key === 'Backspace' && !e.metaKey && !e.ctrlKey && !e.altKey
  if (back && el.value === '' && chips.value.length > 0) {
    e.preventDefault()
    const last = chips.value.at(-1) ?? ''
    chips.value = chips.value.slice(0, -1)
    el.value = last
    return
  }
  const how = exitOf(e)
  if (how === null) return
  e.preventDefault()
  if (how === 'cancel') end('cancel', props.original)
  else if (take()) end(how, chipsText(chips.value))
}
function remove(chip: string): void {
  chips.value = chips.value.filter((c) => c !== chip)
}
function onBlur(): void {
  if (!document.hasFocus() || input.value === null) return
  end('blur', take() ? chipsText(chips.value) : props.original)
}
</script>

<template>
  <span class="relative block">
    <!-- eslint-disable-next-line vuejs-accessibility/click-events-have-key-events, vuejs-accessibility/no-static-element-interactions -- a press on the frame puts the caret in the box; the box is the keyboard's way in -->
    <span
      class="border-primary bg-card ring-primary/20 -mx-2 -my-1 box-border flex w-[calc(100%+1rem)] flex-wrap items-center gap-1 rounded-md border px-1.5 py-1 ring-3"
      :class="refused !== null ? 'border-destructive' : ''"
      @mousedown.self.prevent
      @click.self="input?.focus()"
    >
      <span v-for="chip in chips" :key="chip" class="bg-chip inline-flex items-center gap-0.5 rounded px-1.5 text-xs">
        <span>{{ chip }}</span>
        <button
          type="button"
          tabindex="-1"
          :aria-label="`Remove ${chip}`"
          class="text-muted-foreground hover:text-foreground"
          @mousedown.prevent
          @click="remove(chip)"
        >
          <X aria-hidden="true" class="size-3" />
        </button>
      </span>
      <input
        ref="input"
        type="text"
        :aria-label="`${props.label}: ${chips.length === 0 ? 'none' : chipsText(chips)}`"
        :aria-invalid="refused !== null ? 'true' : undefined"
        :aria-describedby="refused !== null ? `${id}-refused` : undefined"
        autocomplete="off"
        spellcheck="false"
        class="text-foreground min-w-12 flex-1 bg-transparent outline-none"
        @keydown="onKeydown"
        @input="onInput"
        @blur="onBlur"
      />
    </span>
    <span
      v-if="refused !== null"
      :id="`${id}-refused`"
      role="alert"
      class="text-destructive bg-popover absolute top-full left-0 z-20 mt-1 w-max max-w-64 rounded-md border px-2 py-1 text-xs shadow-md"
      >{{ refused }}</span
    >
  </span>
</template>
