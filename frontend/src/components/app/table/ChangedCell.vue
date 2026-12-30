<script setup lang="ts">
// A changed cell under Show changes (S1067, A-transactions TS19a; R2-T25, R2-D34; Part A "Changed cells show the old
// value struck through over the new", 3.20, 3.22): the old value struck through above the new one. The change is
// never told by the strike or a colour alone: the cell's text for a screen reader is "<column>: <new>, was <old>",
// "(empty)" for an empty side. The new value is drawn by the column (the slot), or as `now`'s text.
import { changedWords, EMPTY_SIDE_TEXT } from './changedWords'

const props = defineProps<{
  /** The column's name ("Payee"). */
  label: string
  /** The old value as written; "(empty)" when it was empty. */
  old: string
  /** The new value's text, for the screen reader's words (and drawn when the slot is not given). */
  now: string
}>()
</script>

<template>
  <span class="inline-flex flex-col">
    <span class="sr-only">{{ changedWords(props.label, props.now, props.old) }}</span>
    <s aria-hidden="true" class="text-muted-foreground decoration-1">{{ props.old }}</s>
    <span aria-hidden="true">
      <slot>{{ props.now === '' ? EMPTY_SIDE_TEXT : props.now }}</slot>
    </span>
  </span>
</template>
