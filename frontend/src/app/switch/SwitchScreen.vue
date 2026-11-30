<script setup lang="ts">
// The switch's card in the main region (S0195; A1, like the boot's in-shell card): its progress (status: the heading,
// the job's text, Stay while offered, Cancel while offered), its ends (ProblemCard) and a broken switch (alert, no
// action). Focus on arrival (the Keyboard board): Stay or Cancel when offered, else the card; a status update never
// moves focus, only a change of what can be pressed (Stay gone at the close, Cancel gone once the job runs) moves it
// to what is there now.
import { computed, nextTick, ref, watch } from 'vue'

import { Button } from '../../components/ui/button'
import ProblemCard from './ProblemCard.vue'
import type { ChoiceAction, Strip, SwitchScreen } from './view'

const props = defineProps<{ screen: SwitchScreen; refusal: Strip | null }>()
const emit = defineEmits<{
  stay: []
  cancel: []
  choose: [action: Exclude<ChoiceAction, 'keep'>]
  keep: [confirm: string]
}>()

const card = ref<HTMLElement | null>(null)
const action = ref<HTMLElement | null>(null)

/** What focus rests on: the one action offered, or the card. Changes only when what can be pressed changes. */
const focusTarget = computed(() => {
  const s = props.screen
  if (s.kind !== 'progress') return s.kind
  return s.stay !== null ? 'stay' : s.cancel ? 'cancel' : 'status'
})
watch(
  focusTarget,
  (target) => {
    if (target === 'problem') return // ProblemCard focuses itself
    void nextTick(() => {
      const button = action.value?.querySelector('button')
      if (button) button.focus()
      else card.value?.focus()
    })
  },
  { immediate: true },
)
</script>

<template>
  <ProblemCard
    v-if="props.screen.kind === 'problem'"
    :problem="props.screen.problem"
    :refusal="props.refusal"
    :focus-on-arrival="true"
    @choose="emit('choose', $event)"
    @keep="emit('keep', $event)"
  />
  <div v-else class="flex flex-1 items-center justify-center p-4">
    <div
      ref="card"
      tabindex="-1"
      :role="props.screen.kind === 'broken' ? 'alert' : 'status'"
      class="bg-card shadow-card flex w-full max-w-md flex-col gap-2 rounded-xl p-5 focus-visible:outline-2"
    >
      <h1 class="text-lg font-bold">{{ props.screen.heading }}</h1>
      <template v-if="props.screen.kind === 'progress'">
        <div aria-hidden="true" class="bg-muted h-1 overflow-hidden rounded-full">
          <div class="bg-primary h-1 w-2/5 animate-pulse rounded-full"></div>
        </div>
        <p v-if="props.screen.detail" class="text-sm">{{ props.screen.detail }}</p>
        <p v-if="props.refusal" class="bg-notice-warning text-notice-warning-foreground rounded-md p-2 text-sm">
          <strong class="font-semibold">{{ props.refusal.title }}</strong>
          {{ props.refusal.body }}
        </p>
        <div ref="action" class="flex gap-2 pt-1">
          <Button v-if="props.screen.stay" variant="outline" class="self-start" @click="emit('stay')">{{
            props.screen.stay
          }}</Button>
          <Button v-else-if="props.screen.cancel" variant="outline" class="self-start" @click="emit('cancel')"
            >Cancel</Button
          >
        </div>
      </template>
      <p v-else-if="props.screen.lead" class="text-sm">{{ props.screen.lead }}</p>
    </div>
  </div>
</template>
