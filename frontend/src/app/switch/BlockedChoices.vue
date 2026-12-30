<script setup lang="ts">
// The blocked screen's choices (B2; owner, 2026-11-30): one numbered list, one Tab stop. ↑ and ↓ or a number key move
// to a choice, Enter or Space presses the focused one (the brief's "↑ ↓ or keys 1–5, then Enter": a number never
// presses by itself); one action per press. Keep the files as
// they are now opens its confirmation (the server's offer text; focus on Cancel, Esc = Cancel, focus back on Keep);
// its press sends the offer's id once.
import { ref } from 'vue'

import ConfirmDialog from '../../components/app/ConfirmDialog.vue'
import { KEYS } from '../../components/app/keyActions'
import { ariaKeys, chordIndex, withModifier } from '../../components/app/keyGroups'
import { Button } from '../../components/ui/button'
import { rovingIndex } from '../../components/app/roving'
import type { Choice, ChoiceAction, ProblemScreen } from './view'

const props = defineProps<{ choices: readonly Choice[]; keep: ProblemScreen['keep'] }>()
const emit = defineEmits<{ choose: [action: Exclude<ChoiceAction, 'keep'>]; keep: [confirm: string] }>()

const stop = ref(0)
const list = ref<HTMLElement | null>(null)
const confirming = ref(false)

function press(choice: Choice): void {
  if (choice.action === 'keep') confirming.value = true
  else emit('choose', choice.action)
}

function focusAt(i: number): void {
  stop.value = i
  list.value?.querySelectorAll<HTMLElement>('button')[i]?.focus()
}

/** A number key (the key registry's `switch.choice`; plain keys, so the platform does not change them) goes to its
 * choice; ↑ ↓ Home End rove. */
function onKey(e: KeyboardEvent, i: number): void {
  if (withModifier(e)) return
  const n = chordIndex(KEYS.switch.choice, e, true)
  if (n >= 0 && n < props.choices.length) {
    e.preventDefault()
    focusAt(n)
    return
  }
  // eslint-disable-next-line ft/keys-through-registry -- native: roving focus in a list (↑ ↓ Home End)
  const next = rovingIndex(i, e.key, props.choices.length)
  if (next === null) return
  e.preventDefault()
  focusAt(next)
}

/** The roving tab stop's attributes and listeners for choice `i`, passed to the button's root element (the type gate
 * accepts no `tabindex` or key listener named on a vendored component; Vue passes these to its `<button>`). */
function roving(i: number): Record<string, unknown> {
  return {
    tabindex: i === stop.value ? 0 : -1,
    onKeydown: (e: KeyboardEvent) => {
      onKey(e, i)
    },
    onFocus: () => {
      stop.value = i
    },
  }
}

function confirmKeep(): void {
  const keep = props.keep
  confirming.value = false
  if (keep !== null) emit('keep', keep.confirm)
}

/** Focus the list's Tab stop (for the screen's own focus rule). */
function focus(): void {
  focusAt(stop.value)
}
defineExpose({ focus })
</script>

<template>
  <ol ref="list" aria-label="What to do" class="flex flex-col gap-1">
    <li v-for="(choice, i) in props.choices" :key="choice.action">
      <Button
        variant="ghost"
        class="w-full justify-start gap-3"
        :aria-keyshortcuts="ariaKeys(KEYS.switch.choice, true, i)"
        v-bind="roving(i)"
        @click="press(choice)"
      >
        <span aria-hidden="true" class="bg-muted text-muted-foreground rounded px-1.5 text-xs font-semibold">{{
          i + 1
        }}</span>
        <span>{{ choice.label }}</span>
      </Button>
    </li>
  </ol>
  <ConfirmDialog
    v-if="props.keep"
    v-model:open="confirming"
    :title="props.keep.title"
    :body="props.keep.body"
    safe="Cancel"
    action="Keep the files as they are now"
    @confirm="confirmKeep"
  />
</template>
