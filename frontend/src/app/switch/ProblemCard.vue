<script setup lang="ts">
// Why a workspace did not open, and the ways on (S0195; A1's end card, B2's blocked screen): the server's message as
// the heading, its cause and next step; above them a strip for what the last press did or why it was refused (the
// server's words; focused when it appears, role alert); on the blocked screen the files as a plain list, then the
// numbered choices; elsewhere the choices as buttons, Retry first. Focus on arrival (`focusOnArrival`): Retry or the
// heading, as the screen says; never a destructive action.
import { computed, nextTick, onMounted, ref, watch } from 'vue'

import { Button } from '../../components/ui/button'
import BlockedChoices from './BlockedChoices.vue'
import type { ChoiceAction, ProblemScreen, Strip } from './view'

const props = defineProps<{ problem: ProblemScreen; refusal: Strip | null; focusOnArrival: boolean }>()
const emit = defineEmits<{ choose: [action: Exclude<ChoiceAction, 'keep'>]; keep: [confirm: string] }>()

const heading = ref<HTMLElement | null>(null)
const strip = ref<HTMLElement | null>(null)
const buttons = ref<HTMLElement | null>(null)
const strips = computed(() => [props.refusal, props.problem.acted].filter((s): s is Strip => s !== null))

const TONES: Record<Strip['tone'], string> = {
  info: 'bg-muted',
  warning: 'bg-notice-warning text-notice-warning-foreground',
  error: 'bg-notice-warning text-notice-warning-foreground',
}

function focusArrival(): void {
  if (strips.value.length > 0) strip.value?.focus()
  else if (props.problem.focus === 'retry') buttons.value?.querySelector('button')?.focus()
  else heading.value?.focus()
}

onMounted(() => {
  if (props.focusOnArrival) void nextTick(focusArrival)
})
// A new strip (an outcome, a refusal) takes focus, so it is read and the screen is entered from it.
watch(
  () => strips.value[0],
  (now, before) => {
    if (now !== undefined && now !== before) void nextTick(() => strip.value?.focus())
  },
)
</script>

<template>
  <div class="flex flex-1 items-start justify-center p-4 sm:items-center">
    <div role="alert" class="bg-card shadow-card flex w-full max-w-2xl flex-col gap-3 rounded-xl p-5">
      <div v-if="strips.length > 0" ref="strip" tabindex="-1" class="flex flex-col gap-1 focus-visible:outline-2">
        <p v-for="(s, i) in strips" :key="i" :class="TONES[s.tone]" class="rounded-md p-2 text-sm">
          <strong class="font-semibold">{{ s.title }}</strong>
          {{ s.body }}
        </p>
      </div>
      <h1 ref="heading" tabindex="-1" class="text-lg font-bold focus-visible:outline-2">{{ props.problem.heading }}</h1>
      <p v-if="props.problem.cause" class="text-sm">{{ props.problem.cause }}</p>
      <p v-if="props.problem.nextStep" class="text-muted-foreground text-sm">{{ props.problem.nextStep }}</p>
      <template v-if="props.problem.files !== null">
        <ul
          v-if="props.problem.files.length > 0"
          aria-label="Files"
          class="border-hairline flex flex-col border-t pt-2"
        >
          <li v-for="f in props.problem.files" :key="f.name + f.detail" class="py-1 text-sm">
            <span class="font-semibold break-all">{{ f.name }}</span>
            <span class="text-muted-foreground block break-all">{{ f.detail }}</span>
          </li>
        </ul>
        <BlockedChoices
          v-if="props.problem.choices.length > 0"
          :choices="props.problem.choices"
          :keep="props.problem.keep"
          @choose="emit('choose', $event)"
          @keep="emit('keep', $event)"
        />
      </template>
      <div v-else-if="props.problem.choices.length > 0" ref="buttons" class="flex flex-wrap gap-2 pt-1">
        <Button
          v-for="(c, i) in props.problem.choices"
          :key="c.action"
          :variant="i === 0 ? 'default' : c.action === 'stay' ? 'ghost' : 'outline'"
          @click="c.action !== 'keep' && emit('choose', c.action)"
          >{{ c.label }}</Button
        >
      </div>
    </div>
  </div>
</template>
