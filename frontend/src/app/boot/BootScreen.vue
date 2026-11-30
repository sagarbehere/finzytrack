<script setup lang="ts">
// The boot states inside the shell (CAP-DATA-BOOT; S0175; the board `BootInShell.dc.html`, owner 2026-11-29: "I
// want Boot states B"): one card in the main region. A problem is the server's own words: its message as the
// heading, its cause sentence, its next step. Since S0195 a problem shows on the switch screens' card (ProblemCard)
// with its ways out: Retry, and on the blocked screen (B2) Keep the files as they are now, each pressed through the
// switch's route (the press names the boot's workspace by its key). Not yet: Choose its new place, Open another
// workspace, Copy diagnostics (BL-0333). Like every screen that replaces the page, a problem's card takes focus on its
// heading (or its strip) on arrival (the Keyboard board; S0195 round 1, V6).
import { Button } from '../../components/ui/button'
import ProblemCard from '../switch/ProblemCard.vue'
import type { ChoiceAction, ProblemScreen, Strip } from '../switch/view'
import { bootHeading, type ShellBoot } from './useBoot'

const props = defineProps<{
  view: Exclude<ShellBoot, { kind: 'ready' }>
  problem: ProblemScreen | null
  refusal: Strip | null
}>()
const emit = defineEmits<{ retry: []; choose: [action: Exclude<ChoiceAction, 'keep'>]; keep: [confirm: string] }>()
</script>

<template>
  <ProblemCard
    v-if="props.view.kind === 'problem' && props.problem"
    :problem="props.problem"
    :refusal="props.refusal"
    @choose="emit('choose', $event)"
    @keep="emit('keep', $event)"
  />
  <div v-else class="flex flex-1 items-center justify-center p-4">
    <div
      :role="props.view.kind === 'problem' || props.view.kind === 'unreachable' ? 'alert' : 'status'"
      class="bg-card shadow-card flex w-full max-w-md flex-col gap-2 rounded-xl p-5"
    >
      <template v-if="props.view.kind === 'starting'">
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
      </template>
      <template v-else-if="props.view.kind === 'recovering'">
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
        <div aria-hidden="true" class="bg-muted h-1 overflow-hidden rounded-full">
          <div class="bg-primary h-1 w-2/5 animate-pulse rounded-full"></div>
        </div>
        <p class="text-sm">Finzytrack checks for changes that were not finished, then opens your workspace.</p>
      </template>
      <template v-else-if="props.view.kind === 'opening'">
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
        <div aria-hidden="true" class="bg-muted h-1 overflow-hidden rounded-full">
          <div class="bg-primary h-1 w-2/5 animate-pulse rounded-full"></div>
        </div>
        <p class="text-sm">Finzytrack reads your ledger, then opens your workspace.</p>
      </template>
      <template v-else-if="props.view.kind === 'welcome'">
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
        <p class="text-sm">No workspace is open.</p>
      </template>
      <template v-else-if="props.view.kind === 'problem'">
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
        <p v-if="props.view.cause" class="text-sm">{{ props.view.cause }}</p>
        <p class="text-muted-foreground text-sm">{{ props.view.nextStep }}</p>
      </template>
      <template v-else>
        <h1 class="text-lg font-bold">{{ bootHeading(props.view) }}</h1>
        <p class="text-sm">Check that Finzytrack is still running, then try again.</p>
        <Button class="self-start" @click="emit('retry')">Try again</Button>
      </template>
    </div>
  </div>
</template>
