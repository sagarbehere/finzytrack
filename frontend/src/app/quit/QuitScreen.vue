<script setup lang="ts">
// The quit's card in the main region (S0195; C2; the switch mock-up's Quit boards): the server's text while the quit
// finishes, nothing to press at first, then after the display delay an outline "Quit anyway…" button, which never takes
// focus by itself (focus rests on the status). Its confirmation is the server's (first sentence the title): "Keep
// waiting" first and focused, Esc = Keep waiting, focus back on "Quit anyway…". A changed confirmation is shown in
// the same dialog, focus back on Keep waiting, and is never sent by itself. Waiting is the obvious default (owner,
// 2026-11-30, S0190).
import { nextTick, onMounted, ref } from 'vue'

import ConfirmDialog from '../../components/app/ConfirmDialog.vue'
import { Button } from '../../components/ui/button'
import { splitSentence } from '../switch/view'
import type { QuitDialog } from './useQuit'
import type { QuitScreen } from './view'

const props = defineProps<{
  screen: Exclude<QuitScreen, { kind: 'none' }>
  anyway: boolean
  dialog: QuitDialog | null
}>()
const emit = defineEmits<{ open: []; keepWaiting: []; confirm: [] }>()

const card = ref<HTMLElement | null>(null)
onMounted(() => void nextTick(() => card.value?.focus()))

function confirmation(d: QuitDialog): { title: string; body: string } {
  return splitSentence(d.shown.confirm ?? '')
}

function setOpen(open: boolean): void {
  if (!open) emit('keepWaiting')
}
</script>

<template>
  <div class="flex flex-1 items-center justify-center p-4">
    <div
      ref="card"
      tabindex="-1"
      role="status"
      class="bg-card shadow-card flex w-full max-w-md flex-col gap-2 rounded-xl p-5 focus-visible:outline-2"
    >
      <h1 class="text-lg font-bold">{{ props.screen.heading }}</h1>
      <div
        v-if="props.screen.kind === 'finishing'"
        aria-hidden="true"
        class="bg-muted h-1 overflow-hidden rounded-full"
      >
        <div class="bg-primary h-1 w-2/5 animate-pulse rounded-full"></div>
      </div>
      <Button
        v-if="props.screen.kind === 'finishing' && props.anyway"
        variant="outline"
        class="self-start"
        @click="emit('open')"
        >Quit anyway…</Button
      >
    </div>
  </div>
  <ConfirmDialog
    :open="props.dialog !== null"
    :title="props.dialog ? confirmation(props.dialog).title : ''"
    :body="props.dialog ? confirmation(props.dialog).body : ''"
    :strip="props.dialog?.refusal ?? null"
    safe="Keep waiting"
    action="Quit anyway"
    destructive
    @update:open="setOpen"
    @confirm="emit('confirm')"
  />
</template>
